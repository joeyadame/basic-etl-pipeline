import os
from dataclasses import dataclass

from dotenv import load_dotenv


DEFAULT_DATABASE_URL = "postgresql+psycopg2://postgres@localhost:5432/eia_energy"


class ConfigurationError(Exception):
    """Raised when required runtime configuration is missing or invalid."""


@dataclass(frozen=True)
class PipelineConfig:
    eia_api_key: str
    database_url: str
    table_name: str
    request_timeout_seconds: float
    page_size: int


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise ConfigurationError(f"Missing required environment variable: {name}")
    return value


def _positive_int_env(name: str, default: int) -> int:
    value = os.getenv(name, str(default))
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer; received {value!r}") from exc
    if parsed <= 0:
        raise ConfigurationError(f"{name} must be greater than zero; received {parsed}")
    return parsed


def _positive_float_env(name: str, default: float) -> float:
    value = os.getenv(name, str(default))
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number; received {value!r}") from exc
    if parsed <= 0:
        raise ConfigurationError(f"{name} must be greater than zero; received {parsed}")
    return parsed


def load_pipeline_config() -> PipelineConfig:
    load_dotenv()

    return PipelineConfig(
        eia_api_key=_required_env("EIA_API_KEY"),
        database_url=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
        table_name=os.getenv("DAILY_GENERATION_TABLE", "daily_generation"),
        request_timeout_seconds=_positive_float_env("REQUEST_TIMEOUT_SECONDS", 30.0),
        page_size=_positive_int_env("EIA_PAGE_SIZE", 5000),
    )
