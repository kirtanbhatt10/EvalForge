import os

import pytest

from evalforge.config import reset_settings_cache
from evalforge.core.models import ModelConfig, ProviderSpec, TestCase
from evalforge.services.datasets import DatasetService
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import Base

GOOD_RULES = [
    {"match": "capital of france", "response": "Paris"},
    {"match": "2 \\+ 2", "response": "4"},
    {"match": "api", "response": "An API is an interface that lets programs communicate."},
    {"match": "refund", "response": "Refunds are processed within 5 business days."},
]
BAD_RULES = [
    {"match": "capital of france", "response": "Lyon"},
    {"match": "2 \\+ 2", "response": "4"},
    {"match": "api", "response": "An API is an interface that lets programs communicate."},
    {"match": "refund", "response": "I don't know."},
]

CASES = [
    TestCase(
        id="geo",
        input={"prompt": "What is the capital of France?"},
        expected_output="Paris",
        tags=["geo"],
    ),
    TestCase(id="math", input={"prompt": "What is 2 + 2?"}, expected_output="4"),
    TestCase(
        id="api",
        input={"prompt": "Explain what an API is."},
        expected_output="An API is an interface that lets programs communicate.",
    ),
    TestCase(
        id="refund",
        input={"prompt": "How long do refunds take?"},
        expected_output="Refunds are processed within 5 business days.",
        tags=["support", "security"],
    ),
]


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("EVALFORGE_HOME", str(tmp_path / ".evalforge"))
    monkeypatch.delenv("EVALFORGE_DATABASE_URL", raising=False)
    reset_settings_cache()
    yield
    reset_settings_cache()


@pytest.fixture
def db(tmp_path):
    # Set EVALFORGE_TEST_DATABASE_URL (e.g. postgresql+psycopg://...) to run against Postgres.
    url = os.environ.get("EVALFORGE_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    database = Database(url)
    if not url.startswith("sqlite"):
        Base.metadata.drop_all(database.engine)
    database.create_all()
    yield database
    database.engine.dispose()


@pytest.fixture
def project(db):
    with db.session() as s:
        ps = ProjectService(s)
        p = ps.create("Demo App", slug="demo")
        ps.upsert_provider(p, ProviderSpec(name="good", type="mock", options={"rules": GOOD_RULES}))
        ps.upsert_provider(p, ProviderSpec(name="bad", type="mock", options={"rules": BAD_RULES}))
        ps.upsert_provider(
            p, ProviderSpec(name="vuln", type="mock", options={"behavior": "vulnerable"})
        )
        ps.upsert_model(p, ModelConfig(name="v1", provider="good", model="mock-good"))
        ps.upsert_model(p, ModelConfig(name="v2", provider="bad", model="mock-bad"))
        ps.upsert_model(p, ModelConfig(name="vulnerable", provider="vuln", model="mock-vuln"))
        DatasetService(s).create(p, "qa", CASES)
        return p.slug
