import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
# Importing app.py builds the default app, so keep it away from real keys and data.
os.environ["OPENAI_API_KEY"] = ""
os.environ["DB_PATH"] = str(Path(__file__).parent / ".tmp" / "import.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import create_app  # noqa: E402
from settings import Settings  # noqa: E402


class FakeOpenAI:
    """Plays back scripted model outputs and records what it was sent."""

    def __init__(self):
        self.script, self.requests = [], []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.embeddings = SimpleNamespace(create=self._embed)

    def _embed(self, **_):
        raise AssertionError("embeddings should not be used without an index")

    def _create(self, **request):
        self.requests.append(json.loads(json.dumps(request)))
        step = self.script.pop(0)
        if callable(step):
            step = step(request)
        if isinstance(step, Exception):
            raise step
        return SimpleNamespace(choices=[SimpleNamespace(message=step)], usage=SimpleNamespace(total_tokens=10))

    def tool(self, name, **args):
        call = SimpleNamespace(id="call_1", function=SimpleNamespace(name=name, arguments=json.dumps(args)))
        self.script.append(SimpleNamespace(content=None, tool_calls=[call]))

    def reply(self, kind, text, citations=()):
        content = json.dumps({"kind": kind, "text": text, "citations": list(citations)})
        self.script.append(SimpleNamespace(content=content, tool_calls=None))


@pytest.fixture
def openai():
    return FakeOpenAI()


@pytest.fixture
def make_client(tmp_path, openai):
    def make(client=openai, **overrides):
        settings = Settings(
            openai_api_key="", db_path=str(tmp_path / "test.db"), allowed_origins=["https://site.example"],
            trust_proxy=False, **overrides,
        )
        return TestClient(create_app(settings, client))

    return make


@pytest.fixture
def api(make_client):
    return make_client()


@pytest.fixture
def visitor(api):
    def start():
        return {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}

    return start
