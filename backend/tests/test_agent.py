from types import SimpleNamespace

import httpx2
import openai as sdk
import pytest
from openai import OpenAIError

from agent import MAX_STEPS, NOT_FOUND, tool_schemas

QUESTION = "Which CMS runs the yacht booking site?"


def ask(api, headers, message=QUESTION):
    return api.post("/api/chat", json={"message": message}, headers=headers)


def test_answer_cites_a_passage_that_was_really_retrieved(api, visitor, openai):
    openai.tool("search_knowledge", query="Payload CMS collections: boats, routes, extras, coupons")
    openai.reply("answer", "Payload CMS.", ["book-that-boat#payload-cms-implementation-key-cms-collections"])
    body = ask(api, visitor()).json()
    assert body["kind"] == "answer"
    assert body["tools"] == ["search_knowledge"]
    assert "Reusable vessel taxonomy" in body["sources"][0]["text"]
    assert body["sources"][0]["url"].startswith("https://github.com/muhammadshiraz/")
    # The model was given the passages themselves, not a placeholder.
    assert "Reusable vessel taxonomy" in openai.requests[1]["messages"][-1]["content"]


@pytest.mark.parametrize("kind", ["answer", "chat"])
@pytest.mark.parametrize("citations", [[], ["made-up#source"]])
def test_unsupported_answer_becomes_a_refusal(api, visitor, openai, kind, citations):
    openai.tool("search_knowledge", query="revenue")
    openai.reply(kind, "Revenue was $5 million.", citations)
    body = ask(api, visitor(), "What was the revenue?").json()
    assert body["kind"] == "not_found"
    assert body["response"] == NOT_FOUND
    assert body["sources"] == []


def test_answer_without_searching_is_refused(api, visitor, openai):
    openai.reply("answer", "Canberra.", ["book-that-boat#my-role"])
    assert ask(api, visitor(), "Capital of Australia?").json()["kind"] == "not_found"


def test_unknown_tool_and_bad_arguments_do_not_crash(api, visitor, openai):
    openai.tool("delete_everything")
    openai.tool("search_knowledge", wrong="field")
    openai.reply("not_found", "")
    body = ask(api, visitor()).json()
    assert body["tools"] == ["unknown", "search_knowledge"]
    assert "invalid arguments" in openai.requests[-1]["messages"][-1]["content"]


def test_tool_loop_stops(api, visitor, openai):
    for _ in range(MAX_STEPS + 3):
        openai.tool("search_knowledge", query="yacht")
    assert ask(api, visitor()).status_code == 502
    assert len(openai.requests) == MAX_STEPS
    assert openai.requests[0]["tool_choice"] == "required"
    assert openai.requests[-1]["tool_choice"]["function"]["name"] == "reply"


def test_provider_errors_are_not_leaked(api, visitor, openai):
    openai.script.append(OpenAIError("secret detail sk-123"))
    response = ask(api, visitor())
    assert response.status_code == 502
    assert "sk-123" not in response.text


REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")


def api_error(kind, status, **body):
    response = httpx2.Response(status, request=REQUEST)
    return kind("secret detail sk-123", response=response, body=body)


@pytest.mark.parametrize(
    "error, reason",
    [
        # The code and type OpenAI really sent for an empty balance in December 2026.
        (api_error(sdk.RateLimitError, 429, code="credit_balance_exhausted", type="insufficient_quota"), "out of credit"),
        (api_error(sdk.RateLimitError, 429, code="rate_limit_exceeded", type="requests"), "request limit"),
        (api_error(sdk.AuthenticationError, 401, code="invalid_api_key"), "API key"),
        (api_error(sdk.NotFoundError, 404, code="model_not_found"), "model was not found"),
        (api_error(sdk.InternalServerError, 500), "could not get a response"),
        (sdk.APITimeoutError(request=REQUEST), "could not get a response"),
    ],
)
def test_when_openai_is_unavailable_chat_returns_passages(api, visitor, openai, caplog, error, reason):
    openai.script.append(error)
    response = ask(api, visitor())
    body = response.json()
    assert response.status_code == 200
    assert body["kind"] == "search" and len(body["sources"]) == 4
    assert reason in body["response"]
    assert "sk-123" not in response.text + caplog.text
    assert QUESTION not in caplog.text
    assert type(error).__name__ in caplog.text


def test_a_rejected_request_is_an_error_not_a_search(api, visitor, openai):
    openai.script.append(api_error(sdk.BadRequestError, 400, code="invalid_request_error"))
    response = ask(api, visitor())
    assert response.status_code == 502
    assert "sk-123" not in response.text


def test_plain_text_is_an_error_not_an_answer(api, visitor, openai):
    openai.script.append(SimpleNamespace(content="Trust me, it is Payload.", tool_calls=None))
    assert ask(api, visitor()).status_code == 502


def test_malformed_reply_is_sent_back_for_correction(api, visitor, openai):
    openai.tool("reply", kind="answer")
    openai.reply("not_found", "")
    assert ask(api, visitor()).json()["kind"] == "not_found"
    assert "valid arguments" in openai.requests[1]["messages"][-1]["content"]


def test_reply_sent_together_with_a_search_must_wait_for_the_results(api, visitor, openai):
    openai.tool("search_knowledge", query="yacht")
    openai.reply("answer", "Guess.", ["book-that-boat#my-role"])
    both = [step.tool_calls[0] for step in openai.script]
    openai.script = [SimpleNamespace(content=None, tool_calls=both)]
    openai.reply("not_found", "")
    body = ask(api, visitor()).json()
    assert body["kind"] == "not_found" and body["tools"] == ["search_knowledge"]
    assert len(openai.requests) == 2


def test_groq_malformed_tool_call_is_retried(api, visitor, openai):
    openai.script.append(api_error(sdk.BadRequestError, 400, code="tool_use_failed"))
    openai.reply("chat", "Hello.")
    assert ask(api, visitor(), "hi").json()["response"] == "Hello."


def test_tool_schemas_meet_strict_mode_rules():
    for tool in tool_schemas():
        schema = tool["function"]["parameters"]
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
