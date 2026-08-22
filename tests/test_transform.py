import pandas as pd
import pytest

from transform import transform_dataframe
from validate import (
    DomainValidationError,
    DuplicateBusinessKeyError,
    NullValueValidationError,
    SchemaValidationError,
)


def valid_records():
    return [
        {
            "period": "2024-01-01",
            "respondent": "ERCO",
            "fueltype": "NG",
            "value": "100",
        },
        {
            "period": "2024-01-01",
            "respondent": "ERCO",
            "fueltype": "WND",
            "value": 200,
        },
    ]


def test_transform_returns_expected_columns_and_types():
    df = transform_dataframe(valid_records())

    assert df.columns.tolist() == ["period", "respondent", "fueltype", "value"]
    assert pd.api.types.is_datetime64_any_dtype(df["period"])
    assert pd.api.types.is_integer_dtype(df["value"])
    assert df["value"].tolist() == [100, 200]


def test_transform_fails_on_empty_input():
    with pytest.raises(DomainValidationError, match="no records"):
        transform_dataframe([])


def test_transform_fails_on_missing_required_column():
    records = valid_records()
    for record in records:
        record.pop("value")

    with pytest.raises(SchemaValidationError, match="value"):
        transform_dataframe(records)


def test_transform_fails_on_null_required_value():
    records = valid_records()
    records[0]["fueltype"] = None

    with pytest.raises(NullValueValidationError, match="fueltype"):
        transform_dataframe(records)


def test_transform_fails_on_invalid_date():
    records = valid_records()
    records[0]["period"] = "not-a-date"

    with pytest.raises(DomainValidationError, match="period"):
        transform_dataframe(records)


def test_transform_fails_on_non_numeric_value():
    records = valid_records()
    records[0]["value"] = "many"

    with pytest.raises(DomainValidationError, match="value"):
        transform_dataframe(records)


def test_transform_fails_on_duplicate_business_key():
    records = valid_records()
    records[1]["fueltype"] = "NG"

    with pytest.raises(DuplicateBusinessKeyError, match="Duplicate business key"):
        transform_dataframe(records)
