import pytest
from openai import OpenAIError

from agent import MAX_STEPS, NOT_FOUND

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
    assert openai.requests[-1]["tool_choice"] == "none"


def test_provider_errors_are_not_leaked(api, visitor, openai):
    openai.script.append(OpenAIError("secret detail sk-123"))
    response = ask(api, visitor())
    assert response.status_code == 502
    assert "sk-123" not in response.text


def test_malformed_reply_is_an_error_not_an_answer(api, visitor, openai):
    openai.reply("answer", "x")
    openai.script[0].content = "not json"
    assert ask(api, visitor()).status_code == 502


def test_tool_and_reply_schemas_meet_strict_mode_rules():
    from agent import RESPONSE_FORMAT, _tool_schemas

    schemas = [RESPONSE_FORMAT["json_schema"]["schema"]] + [t["function"]["parameters"] for t in _tool_schemas()]
    for schema in schemas:
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
