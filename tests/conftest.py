"""
Test setup shared by all the tests:
a separate SQLite database (the real one is never touched) and a known admin key
"""
import os
import pytest

# Set these before the app is imported: database.py reads DATABASE_URL at import time
TEST_DB = "test_pundit.db"
os.environ["DATABASE_URL"] = f"sqlite:///./{TEST_DB}"
os.environ["ADMIN_KEY"] = "test-admin-key"

if os.path.exists(TEST_DB):
    os.remove(TEST_DB)  # start every run from a fresh, freshly seeded database

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    # "with" runs the apps start-up code (create tables + seed) before the tests
    with TestClient(app) as test_client:
        yield test_client
