import pytest

import config


def test_config_fails_immediately_when_database_url_is_missing(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.setenv("EIA_API_KEY", "test-key")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(
        config.ConfigurationError,
        match="Missing required environment variable: DATABASE_URL",
    ):
        config.load_pipeline_config()
