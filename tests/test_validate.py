import pandas as pd
import pytest

from validate import (
    DomainValidationError,
    DuplicateBusinessKeyError,
    NullValueValidationError,
    RowCountValidationError,
    SchemaValidationError,
    validate_business_key_unique,
    validate_database_postload,
    validate_extraction_records,
    validate_required_columns,
    validate_required_values,
    validate_transformation_preload,
)


def valid_dataframe():
    return pd.DataFrame(
        [
            {
                "period": pd.Timestamp("2024-01-01"),
                "respondent": "ERCO",
                "fueltype": "NG",
                "value": 100,
            },
            {
                "period": pd.Timestamp("2024-01-01"),
                "respondent": "ERCO",
                "fueltype": "WND",
                "value": 200,
            },
        ]
    )


def test_row_count_validations_pass_when_counts_match():
    df = valid_dataframe()

    assert validate_extraction_records("2", [{}, {}]) == 2
    assert validate_transformation_preload(df, 2) == 2
    assert validate_database_postload(2, 2) is True


def test_row_count_validation_fails_when_counts_differ():
    with pytest.raises(RowCountValidationError, match="metadata total"):
        validate_extraction_records(3, [{}, {}])


def test_required_columns_validation_fails_for_missing_column():
    df = valid_dataframe().drop(columns=["value"])

    with pytest.raises(SchemaValidationError, match="value"):
        validate_required_columns(df)


def test_required_values_validation_fails_for_null_required_field():
    df = valid_dataframe()
    df.loc[0, "respondent"] = None

    with pytest.raises(NullValueValidationError, match="respondent"):
        validate_required_values(df)


def test_business_key_validation_fails_for_duplicate_key():
    df = valid_dataframe()
    df.loc[1, "fueltype"] = "NG"

    with pytest.raises(DuplicateBusinessKeyError, match="Duplicate business key"):
        validate_business_key_unique(df)

