import pandas as pd

from validate import (
    EXPECTED_COLUMNS,
    DomainValidationError,
    validate_business_key_unique,
    validate_not_empty,
    validate_required_columns,
    validate_required_values,
)


def _parse_period_column(df):
    try:
        parsed_period = pd.to_datetime(
            df["period"], format="%Y-%m-%d", errors="raise"
        )
    except (TypeError, ValueError) as exc:
        raise DomainValidationError(
            "Column 'period' contains invalid or unparseable date values"
        ) from exc

    if parsed_period.isna().any():
        raise DomainValidationError("Column 'period' contains invalid date values")

    df["period"] = parsed_period


def _parse_value_column(df):
    try:
        numeric_values = pd.to_numeric(df["value"], errors="raise")
    except (TypeError, ValueError) as exc:
        raise DomainValidationError(
            "Column 'value' contains non-numeric values"
        ) from exc

    non_integer_values = numeric_values[numeric_values % 1 != 0]
    if not non_integer_values.empty:
        sample = non_integer_values.head(5).tolist()
        raise DomainValidationError(
            "Column 'value' contains non-integer values, but the database stores "
            f"daily generation as BIGINT; sample={sample}"
        )

    df["value"] = numeric_values.astype("int64")


def transform_dataframe(paginated_response):
    validate_not_empty(paginated_response, "Extraction")

    df = pd.json_normalize(paginated_response)
    validate_required_columns(df, EXPECTED_COLUMNS)

    df = df[list(EXPECTED_COLUMNS)].copy()
    validate_required_values(df, EXPECTED_COLUMNS)

    _parse_period_column(df)
    _parse_value_column(df)
    validate_business_key_unique(df)

    print("[TRANSFORM] Columns:", df.columns.tolist())
    print("[TRANSFORM] Preview of transformed data:")
    print(df.head())

    return df
