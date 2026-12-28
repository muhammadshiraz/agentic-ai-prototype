import json
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).parent.parent))
# Importing app.py builds the default app, so keep it away from real keys and data.
os.environ["OPENAI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["DATABASE_URL"] = ""
os.environ["DB_PATH"] = str(Path(__file__).parent / ".tmp" / "import.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from providers import Provider  # noqa: E402
from settings import Settings  # noqa: E402


class FakeOpenAI:
    """Plays back scripted model outputs and records what it was sent."""

    def __init__(self):
        self.script, self.requests = [], []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(json.loads(json.dumps(request)))
        step = self.script.pop(0)
        if callable(step):
            step = step(request)
        if isinstance(step, Exception):
            raise step
        return SimpleNamespace(choices=[SimpleNamespace(message=step, finish_reason="stop")], usage=SimpleNamespace(total_tokens=10))

    def tool(self, name, **args):
        call = SimpleNamespace(id="call_1", function=SimpleNamespace(name=name, arguments=json.dumps(args)))
        self.script.append(SimpleNamespace(content=None, tool_calls=[call]))

    def no_tool(self):
        self.script.append(SimpleNamespace(content="unchecked text", tool_calls=None))

    def reply(self, kind, text, citations=(), search_again=""):
        content = json.dumps({"kind": kind, "text": text, "citations": list(citations), "search_again": search_again})
        self.script.append(SimpleNamespace(content=content, tool_calls=None))


@pytest.fixture
def openai():
    return FakeOpenAI()


@pytest.fixture(params=["sqlite", "postgres"])
def database_url(request):
    """Run each test on both databases. Postgres tests get a schema of their own."""
    if request.param == "sqlite":
        yield ""
        return
    server = os.getenv("TEST_DATABASE_URL")
    if not server:
        pytest.skip("TEST_DATABASE_URL is not set")
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(server, autocommit=True) as db:
        db.execute(f"CREATE SCHEMA {schema}")
        yield make_conninfo(server, options=f"-c search_path={schema}")
        db.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def make_client(tmp_path, openai, database_url):
    """Each call starts another server that uses the same database."""
    apps = []

    def make(client=openai, **overrides):
        options = {
            "openai_api_key": "", "database_url": database_url, "db_path": str(tmp_path / "test.db"),
            "allowed_origins": ["https://site.example"], "trust_proxy": False, **overrides,
        }
        provider = Provider("OpenAI", client, "test-model", "none", "https://billing", "https://status")
        apps.append(create_app(Settings(**options), provider if client else None))
        return TestClient(apps[-1])

    yield make
    for app in apps:
        app.state.store.close()


@pytest.fixture
def stored():
    """Read every row the server has saved."""

    def read(api):
        with api.app.state.store._db() as db:
            tables = ("sessions", "turns", "notes", "traces", "hits")
            return {t: [dict(row) for row in db.execute(f"SELECT * FROM {t}").fetchall()] for t in tables}

    return read


@pytest.fixture
def api(make_client):
    return make_client()


@pytest.fixture
def visitor(api):
    def start():
        return {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}

    return start
