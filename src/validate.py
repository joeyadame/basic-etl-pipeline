import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


logger = logging.getLogger("eia_etl")
CENTRAL_TIME = ZoneInfo("America/Chicago")
EXPECTED_COLUMNS = ("period", "respondent", "fueltype", "value")
BUSINESS_KEY_COLUMNS = ("period", "respondent", "fueltype")


class PipelineValidationError(Exception):
    """Base exception for data-quality failures in the pipeline."""


class RowCountValidationError(PipelineValidationError):
    """Raised when row counts disagree between pipeline stages."""


class SchemaValidationError(PipelineValidationError):
    """Raised when expected columns are missing."""


class NullValueValidationError(PipelineValidationError):
    """Raised when required fields contain unexpected null values."""


class DuplicateBusinessKeyError(PipelineValidationError):
    """Raised when period + respondent + fueltype is not unique."""


class DomainValidationError(PipelineValidationError):
    """Raised when values cannot be interpreted for this dataset."""


def _coerce_non_negative_int(value, label):
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise RowCountValidationError(
            f"{label} must be an integer; received {value!r}"
        ) from exc

    if parsed < 0:
        raise RowCountValidationError(f"{label} cannot be negative; received {parsed}")

    return parsed


def validate_extraction_records(metadata_total_records, paginated_response):
    """Check API metadata total against the number of extracted records.

    Failure means the extraction stage did not collect the number of records
    that the EIA response advertised.
    """
    if not isinstance(paginated_response, list):
        raise RowCountValidationError("Extracted records must be a list of API records")

    expected_count = _coerce_non_negative_int(
        metadata_total_records, "API metadata total"
    )
    actual_count = len(paginated_response)
    if actual_count == expected_count:
        return actual_count

    raise RowCountValidationError(
        f"API metadata total is {expected_count}, but extracted {actual_count} records"
    )


def validate_transformation_preload(df, verified_record_count):
    """Check transformed row count against verified extracted record count.

    Failure means transformation dropped or added rows unexpectedly.
    """
    expected_count = _coerce_non_negative_int(
        verified_record_count, "Verified extracted record count"
    )
    actual_count = len(df)
    if actual_count == expected_count:
        return actual_count

    raise RowCountValidationError(
        f"Transformed row count is {actual_count}, expected {expected_count}"
    )


def validate_database_postload(database_row_count, dataframe_row_count):
    """Check loaded database row count against transformed DataFrame rows.

    Failure means the database table does not contain the same number of rows
    that the loader attempted to write.
    """
    database_count = _coerce_non_negative_int(database_row_count, "Database row count")
    expected_count = _coerce_non_negative_int(
        dataframe_row_count, "Transformed DataFrame row count"
    )

    if database_count == expected_count:
        return True

    raise RowCountValidationError(
        f"Loaded table row count is {database_count}, expected {expected_count}"
    )


def validate_not_empty(records_or_df, stage_name):
    """Check that a stage did not produce empty data for this required dataset.

    Failure means the pipeline has no ERCOT daily fuel-type records to load.
    """
    if len(records_or_df) == 0:
        raise DomainValidationError(f"{stage_name} produced no records")


def validate_required_columns(df, required_columns=EXPECTED_COLUMNS):
    """Check that all required dataset columns are present.

    Failure means the EIA response shape changed or transformation received
    malformed input.
    """
    missing_columns = [column for column in required_columns if column not in df.columns]
    if missing_columns:
        raise SchemaValidationError(
            "Missing required column(s): " + ", ".join(missing_columns)
        )


def validate_required_values(df, required_columns=EXPECTED_COLUMNS):
    """Check that required fields are not null.

    Failure means a required business field cannot be safely loaded or queried.
    Nulls in unrelated extra fields are not rejected by this check.
    """
    validate_required_columns(df, required_columns)

    null_counts = df[list(required_columns)].isna().sum()
    null_counts = {
        column: int(count) for column, count in null_counts.items() if int(count) > 0
    }
    if null_counts:
        details = ", ".join(
            f"{column}={count}" for column, count in null_counts.items()
        )
        raise NullValueValidationError(
            f"Required field(s) contain null values: {details}"
        )


def validate_business_key_unique(df, key_columns=BUSINESS_KEY_COLUMNS):
    """Check one row per period + respondent + fueltype.

    This key is appropriate for the current endpoint because the dataset is
    faceted to one respondent/timezone and returns daily values by fuel type.
    Failure means the same daily fuel-type observation appears more than once.
    """
    validate_required_columns(df, key_columns)

    duplicate_rows = df[df.duplicated(list(key_columns), keep=False)]
    if not duplicate_rows.empty:
        sample = duplicate_rows[list(key_columns)].head(5).to_dict(orient="records")
        raise DuplicateBusinessKeyError(
            "Duplicate business key row(s) found for "
            + ", ".join(key_columns)
            + f"; sample={sample}"
        )


def validate_daily_coverage(df):
    """Check normalized ERCOT dates before replacing the snapshot.

    EIA can publish late and fuel categories can enter or leave the series.
    Report delays and internal gaps without inventing missing observations.
    """
    now = datetime.now(CENTRAL_TIME)
    first = df["period"].min().date()
    last = df["period"].max().date()
    if last > now.date():
        raise DomainValidationError(f"Future generation date: {last}")

    # EIA typically publishes yesterday's generation by 11 a.m. Eastern.
    expected = now.date() - timedelta(days=1 if now.hour >= 10 else 2)
    if last < expected:
        logger.warning(
            "Latest generation date is %s, expected at least %s", last, expected
        )

    # Count missing dates only between each series' first and last observation.
    coverage = df.groupby(["respondent", "fueltype"])["period"].agg(
        ["min", "max", "nunique"]
    )
    missing = (coverage["max"] - coverage["min"]).dt.days + 1 - coverage["nunique"]
    for (respondent, fuel), days in missing[missing > 0].items():
        logger.warning(
            "%s/%s has %d missing days within its date range", respondent, fuel, days
        )

    logger.info(
        "Coverage: %s through %s, %d distinct days, %d fuel series",
        first, last, df["period"].nunique(), len(coverage),
    )
