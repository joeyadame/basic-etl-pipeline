from dataclasses import dataclass, field

from databricks.sdk import WorkspaceClient


SECRET_SCOPE = "eia-energy-pipeline"


class ConfigurationError(Exception):
    """Raised when required workspace configuration is unavailable or invalid."""


@dataclass(frozen=True)
class PipelineConfig:
    eia_api_key: str = field(repr=False)
    database_url: str = field(repr=False)
    table_name: str = "daily_generation"
    request_timeout_seconds: float = 30.0
    page_size: int = 5000


def _required_secret(secrets, key: str) -> str:
    try:
        value = secrets.get(scope=SECRET_SCOPE, key=key)
    except Exception as exc:
        # SDK and runtime errors may contain sensitive request details.
        raise ConfigurationError(
            f"Cannot read {SECRET_SCOPE}/{key} ({type(exc).__name__}). "
            "Check the key name and READ access to the scope."
        ) from None
    if not value or not value.strip():
        raise ConfigurationError(f"Empty workspace secret: {SECRET_SCOPE}/{key}")
    return value.strip()


def load_pipeline_config() -> PipelineConfig:
    try:
        secrets = WorkspaceClient().dbutils.secrets
    except Exception as exc:
        raise ConfigurationError(
            f"Cannot initialize Databricks workspace access ({type(exc).__name__}). "
            "Run on authenticated Databricks compute."
        ) from None

    return PipelineConfig(
        eia_api_key=_required_secret(secrets, "EIA_API_KEY"),
        database_url=_required_secret(secrets, "DATABASE_URL"),
    )
