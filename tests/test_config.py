from unittest.mock import patch

import pytest

import config


def test_config_fails_immediately_when_database_url_is_missing():
    def get_secret(scope, key):
        return {("eia-energy-pipeline", "EIA_API_KEY"): "test-key"}[(scope, key)]

    with patch("config.WorkspaceClient") as client:
        client.return_value.dbutils.secrets.get.side_effect = get_secret
        with pytest.raises(
            config.ConfigurationError, match="eia-energy-pipeline/DATABASE_URL"
        ):
            config.load_pipeline_config()
