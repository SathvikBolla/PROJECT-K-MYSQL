from dataclasses import replace
import os

import pytest

from backend.config import Settings
from scripts.migrate import migrate


@pytest.fixture(scope="session")
def test_database():
    secret = os.getenv("PK_TEST_DB_PASSWORD")
    if not secret:
        pytest.fail("Configure PK_TEST_DB_PASSWORD and provision the dedicated MySQL test schema")
    settings = replace(Settings.from_env(), database="project_k_mysql_test",
                       username="project_k_test", password=secret, production=False)
    migrate(settings)
    return settings
