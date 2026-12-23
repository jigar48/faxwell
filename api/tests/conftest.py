import os
import tempfile

BASE = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://faxwell:faxwell@localhost:5432/faxwell_test")
API_KEY = "test-integration-key-0123456789"
os.environ.update(
    DATABASE_URL=BASE, STORAGE_DIR=tempfile.mkdtemp(), EXTRACTOR="rules", ENVIRONMENT="development",
    COOKIE_SECURE="false", INTEGRATION_API_KEY=API_KEY, WEBHOOK_URL="http://hooks.test/in",
    WEBHOOK_SECRET="test-webhook-secret-0123456789", MAX_UPLOAD_MB="1", DEMO_MODE="false")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

from app import worker  # noqa: E402
from app.db import engine, session_factory  # noqa: E402
from app.extraction import RulesExtractor  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def schema():
    url = make_url(BASE)
    assert url.database.endswith("_test"), "tests drop the database, so its name must end in _test"
    server = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{url.database}"'))
    command.upgrade(Config("alembic.ini"), "head")
    hashed = hash_password(PASSWORD)
    with session_factory()() as db:
        db.add_all(User(email=f"{r}@example.com", name=r, role=r, password_hash=hashed)
                   for r in ("admin", "reviewer", "viewer"))
        db.commit()


@pytest.fixture(autouse=True)
def clean(schema):
    yield
    with engine().begin() as c:
        c.execute(text("ALTER TABLE audit_events DISABLE TRIGGER USER"))
        c.execute(text("TRUNCATE documents, fields, jobs, extraction_runs, audit_events, sessions"))
        c.execute(text("ALTER TABLE audit_events ENABLE TRIGGER USER"))


@pytest.fixture
def db(schema):
    with session_factory()() as session:
        yield session


@pytest.fixture
def as_role():
    def make(role):
        client = TestClient(app, headers={"x-requested-with": "faxwell"})
        assert client.post("/api/login", json={"email": f"{role}@example.com", "password": PASSWORD}).status_code == 200
        return client
    return make


@pytest.fixture
def client(as_role):
    return as_role("reviewer")


@pytest.fixture
def intake(client):
    """Upload a file, run the worker, and return the document."""
    def go(data, name="fax.pdf", extractor=None):
        response = client.post("/api/documents", files={"file": (name, data)})
        assert response.status_code == 201, response.text
        worker.process_one(extractor or RulesExtractor())
        return client.get(f"/api/documents/{response.json()['id']}").json()
    return go
