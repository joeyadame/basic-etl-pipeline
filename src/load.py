import re

from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from validate import (
    validate_business_key_unique,
    validate_database_postload,
    validate_required_values,
)


VALID_TABLE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_table_identifier(table_name):
    if not VALID_TABLE_IDENTIFIER.fullmatch(table_name):
        raise ValueError(
            "Table name must contain only letters, numbers, and underscores, "
            f"and cannot start with a number; received {table_name!r}"
        )


def _create_daily_generation_table_sql(table_name):
    _validate_table_identifier(table_name)
    return f"""
        CREATE TABLE {table_name} (
            period TIMESTAMP NOT NULL,
            respondent VARCHAR(4) NOT NULL,
            fueltype VARCHAR(3) NOT NULL,
            value BIGINT NOT NULL,
            PRIMARY KEY (period, respondent, fueltype)
        )
    """


def _staging_table_name(table_name):
    return f"{table_name}_staging"


def load_dataframe(df, engine, true_record_count, table_name="daily_generation"):
    _validate_table_identifier(table_name)
    staging_table = _staging_table_name(table_name)
    _validate_table_identifier(staging_table)

    validate_required_values(df)
    validate_business_key_unique(df)

    try:
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE IF EXISTS {staging_table}"))
            connection.execute(text(_create_daily_generation_table_sql(staging_table)))

            df.to_sql(
                name=staging_table,
                con=connection,
                if_exists="append",
                index=False,
                chunksize=1000,
                method="multi",
            )

            staging_count = connection.execute(
                text(f"SELECT COUNT(*) FROM {staging_table}")
            ).scalar_one()
            validate_database_postload(staging_count, true_record_count)

            connection.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
            connection.execute(
                text(f"ALTER TABLE {staging_table} RENAME TO {table_name}")
            )

            loaded_count = connection.execute(
                text(f"SELECT COUNT(*) FROM {table_name}")
            ).scalar_one()
            validate_database_postload(loaded_count, true_record_count)
    except DatabaseError:
        raise
