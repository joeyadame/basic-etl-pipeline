import sys

from sqlalchemy import create_engine
from sqlalchemy.exc import DatabaseError

from config import ConfigurationError, load_pipeline_config
from extract import ExtractionError, extract_api_response
from load import load_dataframe
from transform import transform_dataframe
from validate import (
    PipelineValidationError,
    validate_extraction_records,
    validate_transformation_preload,
)


def run_pipeline():
    config = load_pipeline_config()

    metadata_total_records, paginated_response = extract_api_response(
        config.eia_api_key,
        page_size=config.page_size,
        timeout=config.request_timeout_seconds,
    )
    true_record_count = validate_extraction_records(
        metadata_total_records, paginated_response
    )

    transformed_df = transform_dataframe(paginated_response)
    true_record_count = validate_transformation_preload(
        transformed_df, true_record_count
    )

    engine = create_engine(config.database_url)
    load_dataframe(
        transformed_df,
        engine,
        true_record_count,
        table_name=config.table_name,
    )


if __name__ == "__main__":
    try:
        run_pipeline()
    except ConfigurationError as exc:
        print(f"Pipeline configuration error: {exc}")
        sys.exit(1)
    except ExtractionError as exc:
        print(f"Pipeline failed during extraction: {exc}")
        sys.exit(1)
    except PipelineValidationError as exc:
        print(f"Pipeline validation failed: {exc}")
        sys.exit(1)
    except DatabaseError as exc:
        print(f"Pipeline failed during load: {exc}")
        sys.exit(1)
