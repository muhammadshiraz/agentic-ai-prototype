from types import SimpleNamespace

import httpx2
import openai as sdk
import pytest
from openai import OpenAIError

from agent import Agent, MAX_STEPS, NOT_FOUND, NOT_TOLD, REPLY_FORMAT, parse_reply, tool_schemas
from retrieval import RESULTS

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
    openai.no_tool()
    openai.reply("answer", "Canberra.", ["book-that-boat#my-role"])
    body = ask(api, visitor(), "Capital of Australia?").json()
    assert body["kind"] == "not_found" and "unchecked text" not in str(body)


def test_unknown_tool_and_bad_arguments_do_not_crash(api, visitor, openai):
    openai.tool("delete_everything")
    openai.tool("search_knowledge", wrong="field")
    openai.script = [SimpleNamespace(content=None, tool_calls=[s.tool_calls[0] for s in openai.script])]
    openai.reply("not_found", "")
    body = ask(api, visitor()).json()
    assert body["tools"] == ["unknown", "search_knowledge"]
    assert "invalid arguments" in openai.requests[-1]["messages"][-1]["content"]


def test_model_can_search_again_with_other_words(api, visitor, openai):
    openai.tool("search_knowledge", query="zebra")
    openai.reply("not_found", "", search_again="vessel taxonomy collections")
    openai.reply("answer", "Boat types.", ["book-that-boat#payload-cms-implementation-key-cms-collections"])
    body = ask(api, visitor()).json()
    assert body["kind"] == "answer"
    assert body["tools"] == ["search_knowledge", "search_knowledge"]
    assert "Reusable vessel taxonomy" in openai.requests[2]["messages"][-1]["content"]


def test_searches_are_recorded_for_the_evals_only(api, visitor, openai, stored, monkeypatch):
    turns = []
    run = Agent.run
    monkeypatch.setattr(Agent, "run", lambda *args: turns.append(run(*args)) or turns[-1])
    openai.tool("search_knowledge", query="private zebra")
    openai.reply("not_found", "", search_again="vessel taxonomy collections")
    openai.reply("answer", "Boat types.", ["book-that-boat#payload-cms-implementation-key-cms-collections"])
    response = ask(api, visitor())
    first, second = turns[0].searches
    assert first["query"] == "private zebra"
    assert second["query"] == "vessel taxonomy collections"
    assert "book-that-boat#payload-cms-implementation-key-cms-collections" in second["found"]
    assert "zebra" not in response.text and "zebra" not in str(stored(api))


def test_searching_again_stops(api, visitor, openai):
    openai.tool("search_knowledge", query="yacht")
    for _ in range(MAX_STEPS + 3):
        openai.reply("not_found", "", search_again="yacht")
    assert ask(api, visitor()).json()["kind"] == "not_found"
    assert len(openai.requests) == MAX_STEPS


def test_tools_and_an_enforced_format_never_share_a_request(api, visitor, openai):
    openai.tool("search_knowledge", query="yacht")
    openai.reply("not_found", "")
    ask(api, visitor())
    first, second = openai.requests
    assert "tools" in first and "response_format" not in first
    assert "response_format" in second and "tools" not in second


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
    assert body["kind"] == "search" and len(body["sources"]) == RESULTS
    assert reason in body["response"]
    assert "sk-123" not in response.text + caplog.text
    assert QUESTION not in caplog.text
    assert type(error).__name__ in caplog.text


def test_a_rejected_request_is_an_error_not_a_search(api, visitor, openai):
    openai.script.append(api_error(sdk.BadRequestError, 400, code="invalid_request_error"))
    response = ask(api, visitor())
    assert response.status_code == 502
    assert "sk-123" not in response.text


def plain(text):
    return SimpleNamespace(content=text, tool_calls=None)


def test_plain_text_is_never_shown(api, visitor, openai):
    openai.tool("search_knowledge", query="yacht")
    openai.script.append(plain("Trust me, it is Payload."))
    openai.reply("not_found", "")
    assert ask(api, visitor()).json()["response"] == NOT_FOUND


def test_model_that_never_sends_json_is_an_error_with_a_logged_reason(api, visitor, openai, caplog):
    openai.script = [plain("private words")] * MAX_STEPS
    assert ask(api, visitor()).status_code == 502
    assert "unreadable reply, finish_reason=" in caplog.text
    assert "private words" not in caplog.text and QUESTION not in caplog.text


def test_repeated_tool_failures_fall_back_to_searching_the_question(api, visitor, openai):
    openai.script = [api_error(sdk.BadRequestError, 400, code="tool_use_failed") for _ in range(2)]
    openai.reply("answer", "Payload CMS.", ["book-that-boat#cms-value"])
    body = ask(api, visitor()).json()
    assert body["kind"] == "answer" and body["tools"] == ["search_knowledge"]
    assert "book-that-boat#cms-value" in openai.requests[2]["messages"][-1]["content"]


def test_model_is_told_which_sections_exist(api, visitor, openai):
    openai.no_tool()
    openai.reply("chat", "Hi.")
    ask(api, visitor(), "hi")
    system = openai.requests[0]["messages"][0]["content"]
    assert "Pasban fleet and telematics case study:" in system and "My Role" in system


@pytest.mark.parametrize("code", ["tool_use_failed", "output_parse_failed", "json_validate_failed"])
def test_groq_unreadable_output_is_retried(api, visitor, openai, code):
    openai.script.append(api_error(sdk.BadRequestError, 400, code=code))
    openai.no_tool()
    openai.reply("chat", "Hello.")
    assert ask(api, visitor(), "hi").json()["response"] == "Hello."


@pytest.mark.parametrize(
    "content, kind",
    [
        ('{"kind": "chat", "text": "hi", "citations": []}', "chat"),
        ('{"kind": "search", "text": "hi", "citations": []}', None),
        ('{"kind": "chat"}', None),
        ("}{", None),
        ("", None),
    ],
)
def test_parse_reply(content, kind):
    reply = parse_reply(content)
    assert (reply.kind if reply else None) == kind


def test_tool_schemas_meet_strict_mode_rules():
    schemas = [t["function"]["parameters"] for t in tool_schemas()] + [REPLY_FORMAT["json_schema"]["schema"]]
    for schema in schemas:
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])


def test_a_saved_note_can_be_recalled_without_a_source(api, visitor, openai):
    alice = visitor()
    openai.tool("save_note", key="hiring_role", value="frontend")
    openai.reply("visitor", "Noted.")
    assert ask(api, alice, "Remember I'm hiring for a frontend role").json()["response"] == "Noted."
    openai.no_tool()
    openai.reply("visitor", "A frontend role.")
    body = ask(api, alice, "What am I hiring for?").json()
    assert (body["kind"], body["response"], body["sources"]) == ("chat", "A frontend role.", [])
    # The model is shown the note without having to ask for it.
    assert '{"hiring_role": "frontend"}' in openai.requests[2]["messages"][0]["content"]


def test_nothing_can_be_claimed_about_a_visitor_who_has_said_nothing(api, visitor, openai):
    openai.tool("search_knowledge", query="hiring role")
    openai.reply("visitor", "You are hiring a senior engineer.", ["profile#about"])
    body = ask(api, visitor(), "What am I hiring for?").json()
    assert (body["kind"], body["response"], body["sources"]) == ("chat", NOT_TOLD, [])
    assert "saved notes: none" in openai.requests[0]["messages"][0]["content"]


def test_one_visitors_notes_are_not_shown_to_the_model_for_another(api, visitor, openai):
    alice, bob = visitor(), visitor()
    openai.tool("save_note", key="colour", value="PINEAPPLE")
    openai.reply("visitor", "Noted.")
    ask(api, alice, "Remember it")
    openai.no_tool()
    openai.reply("chat", "Hi.")
    ask(api, bob, "hi")
    assert "PINEAPPLE" not in str(openai.requests[2:])


def test_reply_kinds_are_not_mentioned_while_choosing_tools(api, visitor, openai):
    # gpt-oss calls a reply kind as if it were a tool, and Groq rejects the request.
    openai.no_tool()
    openai.reply("visitor", "")
    ask(api, visitor(), "What am I hiring for?")
    choosing, replying = (request["messages"][0]["content"] for request in openai.requests)
    kinds = REPLY_FORMAT["json_schema"]["schema"]["properties"]["kind"]["enum"]
    assert all(f'"{kind}"' in replying and f'"{kind}"' not in choosing for kind in kinds)
    assert "Pasban" in choosing and "saved notes: none" in choosing
