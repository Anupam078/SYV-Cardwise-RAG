import os
import tempfile
from pathlib import Path

import pytest

# Tests never call a real LLM and use a throwaway database.
os.environ["LLM_PROVIDER"] = "none"
os.environ["EMBEDDINGS"] = "tfidf"
os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")


@pytest.fixture(scope="session")
def container():
    from app.container import build

    return build()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
