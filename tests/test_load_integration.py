import uuid

import pandas as pd
import pytest
from databricks.sdk import WorkspaceClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError, SQLAlchemyError

from config import SECRET_SCOPE
from load import load_dataframe
from validate import RowCountValidationError


pytestmark = pytest.mark.integration


def valid_dataframe(value=100):
    return pd.DataFrame(
        [
            {
                "period": pd.Timestamp("2024-01-01"),
                "respondent": "ERCO",
                "fueltype": "NG",
                "value": value,
            },
            {
                "period": pd.Timestamp("2024-01-01"),
                "respondent": "ERCO",
                "fueltype": "WND",
                "value": 200,
            },
        ]
    )


def fetch_table_rows(engine, table_name):
    with engine.connect() as connection:
        return connection.execute(
            text(
                f"""
                SELECT period, respondent, fueltype, value
                FROM {table_name}
                ORDER BY period, respondent, fueltype
                """
            )
        ).all()


def table_exists(engine, table_name):
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT to_regclass(:table_name) IS NOT NULL"),
            {"table_name": table_name},
        ).scalar_one()


def primary_key_columns(engine, schema_name, table_name):
    with engine.connect() as connection:
        return connection.execute(
            text(
                """
                SELECT kcu.column_name
                FROM information_schema.table_constraints AS tc
                JOIN information_schema.key_column_usage AS kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = :schema_name
                  AND tc.table_name = :table_name
                  AND tc.constraint_type = 'PRIMARY KEY'
                ORDER BY kcu.ordinal_position
                """
            ),
            {"schema_name": schema_name, "table_name": table_name},
        ).scalars().all()


def nullable_columns(engine, schema_name, table_name):
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT column_name, is_nullable
                FROM information_schema.columns
                WHERE table_schema = :schema_name
                  AND table_name = :table_name
                """
            ),
            {"schema_name": schema_name, "table_name": table_name},
        ).all()
    return {row.column_name: row.is_nullable for row in rows}


@pytest.fixture(scope="session")
def database_url():
    # Never fall back to the pipeline's Lakebase database for integration tests.
    try:
        url = WorkspaceClient().dbutils.secrets.get(
            scope=SECRET_SCOPE, key="TEST_DATABASE_URL"
        )
    except Exception as exc:
        pytest.skip(f"Cannot read {SECRET_SCOPE}/TEST_DATABASE_URL ({type(exc).__name__})")
    if not url or not url.strip():
        pytest.skip(f"Empty workspace secret: {SECRET_SCOPE}/TEST_DATABASE_URL")
    return url.strip()


@pytest.fixture(scope="session")
def admin_engine(database_url):
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        engine.dispose()
        pytest.skip(f"PostgreSQL integration database unavailable ({type(exc).__name__})")

    yield engine
    engine.dispose()


@pytest.fixture()
def postgres_schema_engine(database_url, admin_engine):
    schema_name = f"etl_load_test_{uuid.uuid4().hex}"

    with admin_engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema_name}"))

    engine = create_engine(
        database_url,
        connect_args={"options": f"-csearch_path={schema_name}"},
    )

    try:
        yield engine, schema_name
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE"))


def test_successful_load_creates_final_table_with_expected_records_and_constraints(
    postgres_schema_engine,
):
    engine, schema_name = postgres_schema_engine
    table_name = "daily_generation_test"

    load_dataframe(valid_dataframe(), engine, true_record_count=2, table_name=table_name)

    rows = fetch_table_rows(engine, table_name)
    assert [(row.respondent, row.fueltype, row.value) for row in rows] == [
        ("ERCO", "NG", 100),
        ("ERCO", "WND", 200),
    ]
    assert primary_key_columns(engine, schema_name, table_name) == [
        "period",
        "respondent",
        "fueltype",
    ]
    assert nullable_columns(engine, schema_name, table_name) == {
        "period": "NO",
        "respondent": "NO",
        "fueltype": "NO",
        "value": "NO",
    }
    assert table_exists(engine, table_name)
    assert not table_exists(engine, f"{table_name}_staging")


def test_failed_row_count_validation_keeps_existing_final_table(
    postgres_schema_engine,
):
    engine, _ = postgres_schema_engine
    table_name = "daily_generation_test"
    original_df = valid_dataframe(value=100)
    replacement_df = valid_dataframe(value=999)

    load_dataframe(original_df, engine, true_record_count=2, table_name=table_name)

    with pytest.raises(RowCountValidationError, match="Loaded table row count"):
        load_dataframe(
            replacement_df,
            engine,
            true_record_count=3,
            table_name=table_name,
        )

    rows = fetch_table_rows(engine, table_name)
    assert [(row.respondent, row.fueltype, row.value) for row in rows] == [
        ("ERCO", "NG", 100),
        ("ERCO", "WND", 200),
    ]
    assert not table_exists(engine, f"{table_name}_staging")


def test_database_constraint_failure_keeps_existing_final_table(
    postgres_schema_engine,
):
    engine, _ = postgres_schema_engine
    table_name = "daily_generation_test"
    invalid_df = valid_dataframe(value=999)
    invalid_df.loc[0, "respondent"] = "TOO_LONG"

    load_dataframe(valid_dataframe(), engine, true_record_count=2, table_name=table_name)

    with pytest.raises(DatabaseError):
        load_dataframe(invalid_df, engine, true_record_count=2, table_name=table_name)

    rows = fetch_table_rows(engine, table_name)
    assert [(row.respondent, row.fueltype, row.value) for row in rows] == [
        ("ERCO", "NG", 100),
        ("ERCO", "WND", 200),
    ]
    assert not table_exists(engine, f"{table_name}_staging")
