import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from app import create_app
from providers import connect
from settings import Settings


def make_settings(**keys):
    return Settings(**{"groq_api_key": "", "openai_api_key": "", **keys})


@pytest.mark.parametrize(
    "keys, name",
    [
        ({"groq_api_key": "g"}, "Groq"),
        ({"openai_api_key": "o"}, "OpenAI"),
        ({"groq_api_key": "g", "openai_api_key": "o"}, "Groq"),
    ],
)
def test_groq_is_preferred_and_each_key_goes_only_to_its_own_service(keys, name):
    provider = connect(make_settings(**keys))
    assert provider.name == name
    host, key = {"Groq": ("api.groq.com", "g"), "OpenAI": ("api.openai.com", "o")}[name]
    assert provider.client.base_url.host == host
    assert provider.client.api_key == key


def test_no_key_means_no_provider():
    assert connect(make_settings()) is None


def test_groq_never_uses_embeddings():
    assert connect(make_settings(groq_api_key="g")).embed is None


def test_a_full_turn_through_the_real_sdk_follows_groqs_rules(tmp_path):
    """Run the real OpenAI SDK against a stand-in that rejects what Groq's docs say it rejects."""
    seen = []

    def groq(request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.url == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-groq-key"
        assert not ("tools" in body and "response_format" in body), "Groq rejects the two together"
        assert body["reasoning_effort"] in ("low", "medium", "high"), "gpt-oss has no 'none'"
        assert body["model"] == "openai/gpt-oss-120b"
        if len(seen) == 1:
            args = json.dumps({"query": "Pasban driver safety violations"})
            call = {"id": "c1", "type": "function", "function": {"name": "search_knowledge", "arguments": args}}
            message = {"role": "assistant", "content": None, "reasoning": "hidden", "tool_calls": [call]}
        else:
            found = json.loads(body["messages"][-1]["content"])
            reply = {"kind": "answer", "text": "Speed and fatigue.", "citations": [found[0]["id"]]}
            message = {"role": "assistant", "content": json.dumps(reply)}
        return httpx2.Response(
            200,
            json={
                "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    settings = make_settings(groq_api_key="test-groq-key", db_path=str(tmp_path / "t.db"))
    provider = connect(settings)
    provider.client = provider.client.with_options(http_client=httpx2.Client(transport=httpx2.MockTransport(groq)))
    api = TestClient(create_app(settings, provider))
    assert api.get("/").json()["provider"] == "Groq"
    headers = {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}
    body = api.post("/api/chat", json={"message": "What does Pasban track?"}, headers=headers).json()
    assert body["kind"] == "answer" and body["sources"]
    assert len(seen) == 2
