import logging
import sys
from pathlib import Path
from time import monotonic

from sqlalchemy import create_engine
from sqlalchemy.exc import ArgumentError, DatabaseError

# Workspace runners can start with only the Git folder root on the import path.
if "__file__" in globals():
    source_dir = str(Path(__file__).resolve().parent)
    if source_dir not in sys.path:
        sys.path.insert(0, source_dir)

from config import ConfigurationError, load_pipeline_config
from extract import ExtractionError, extract_api_response
from load import load_dataframe
from transform import transform_dataframe
from validate import (
    PipelineValidationError,
    validate_daily_coverage,
    validate_extraction_records,
    validate_transformation_preload,
)


logger = logging.getLogger("eia_etl")


def run_pipeline():
    started = monotonic()
    config = load_pipeline_config()

    metadata_total_records, paginated_response = extract_api_response(
        config.eia_api_key,
        page_size=config.page_size,
        timeout=config.request_timeout_seconds,
    )
    true_record_count = validate_extraction_records(
        metadata_total_records, paginated_response
    )
    logger.info("Extracted %d EIA records", true_record_count)

    transformed_df = transform_dataframe(paginated_response)
    true_record_count = validate_transformation_preload(
        transformed_df, true_record_count
    )
    validate_daily_coverage(transformed_df)

    try:
        engine = create_engine(config.database_url)
    except (ArgumentError, ValueError):
        raise ConfigurationError(
            "DATABASE_URL must be a valid SQLAlchemy PostgreSQL URL."
        ) from None

    try:
        load_dataframe(
            transformed_df,
            engine,
            true_record_count,
            table_name=config.table_name,
        )
    finally:
        engine.dispose()
    logger.info(
        "Committed %d rows to %s in %.1f seconds",
        true_record_count, config.table_name, monotonic() - started,
    )


if __name__ == "__main__":
    # Configure only this pipeline's output, including in a reused workspace session.
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.INFO)

    try:
        run_pipeline()
    except (ConfigurationError, ExtractionError, PipelineValidationError) as exc:
        logger.error("%s: %s", type(exc).__name__, exc)
        sys.exit(1)
    except DatabaseError as exc:
        logger.error(
            "Lakebase load failed (%s, SQLSTATE %s)",
            type(exc.orig).__name__, getattr(exc.orig, "pgcode", None) or "unavailable",
        )
        sys.exit(1)
