from types import SimpleNamespace

import pytest

from store import MAX_NOTES


def say(api, headers, message="hello"):
    return api.post("/api/chat", json={"message": message}, headers=headers)


def test_one_visitors_chat_never_reaches_another(api, visitor, openai):
    alice, bob = visitor(), visitor()
    openai.no_tool()
    openai.reply("chat", "Noted, Alice.")
    assert say(api, alice, "My secret is PINEAPPLE").status_code == 200
    openai.no_tool()
    openai.reply("chat", "Hi Bob.")
    assert say(api, bob).status_code == 200
    assert "PINEAPPLE" not in str(openai.requests[2:4])
    # Control: Alice's own next turn does include it, so the check above means something.
    openai.no_tool()
    openai.reply("chat", "Hi again.")
    say(api, alice)
    assert "PINEAPPLE" in str(openai.requests[4]["messages"])


def test_notes_and_traces_are_private(api, visitor, openai):
    alice, bob = visitor(), visitor()
    openai.tool("save_note", key="colour", value="blue")
    openai.reply("chat", "Saved.")
    say(api, alice, "Remember my colour is blue")
    mine = api.get("/api/session", headers=alice).json()
    assert mine["notes"] == {"colour": "blue"}
    assert mine["traces"][0]["tools"] == ["save_note"]
    assert mine["traces"][0]["model_calls"] == 2
    assert api.get("/api/session", headers=bob).json() == {"notes": {}, "traces": []}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer guess"}, {"Authorization": "Basic abc"}])
def test_every_session_route_needs_a_valid_token(api, headers):
    assert say(api, headers).status_code == 401
    assert api.get("/api/session", headers=headers).status_code == 401
    assert api.delete("/api/session", headers=headers).status_code == 401


@pytest.mark.parametrize("path", ["/api/memory/list", "/api/memory/retrieve/conversation_history"])
def test_old_public_memory_routes_are_gone(api, path):
    assert api.get(path).status_code == 404


def test_deleting_a_session_erases_its_data(api, visitor, openai, stored):
    alice = visitor()
    openai.tool("save_note", key="k", value="v")
    openai.reply("chat", "ok")
    say(api, alice)
    kept = ("sessions", "turns", "notes", "traces")
    assert all(stored(api)[table] for table in kept)
    assert api.delete("/api/session", headers=alice).status_code == 204
    assert api.get("/api/session", headers=alice).status_code == 401
    assert not any(stored(api)[table] for table in kept)


def test_deleting_mid_reply_is_handled(api, visitor, openai):
    alice = visitor()
    openai.no_tool()
    openai.reply("chat", "too late")
    late = openai.script.pop()

    def delete_first(_):
        api.delete("/api/session", headers=alice)
        return late

    openai.script.append(delete_first)
    assert say(api, alice).status_code == 401


def test_expired_session_is_rejected(make_client):
    api = make_client(session_ttl_seconds=-1)
    token = api.post("/api/session").json()["token"]
    assert api.get("/api/session", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_is_not_stored_in_plain_text(api, tmp_path, stored):
    token = api.post("/api/session").json()["token"]
    assert len(stored(api)["sessions"]) == 1 and token not in str(stored(api))
    assert not any(token.encode() in f.read_bytes() for f in tmp_path.iterdir())


def test_note_limit(api, visitor, openai):
    alice = visitor()
    for n in range(MAX_NOTES + 1):
        openai.tool("save_note", key=f"k{n}", value="v")
    # Ask for all of them in a single step.
    calls = [step.tool_calls[0] for step in openai.script]
    openai.script = [SimpleNamespace(content=None, tool_calls=calls)]
    openai.reply("chat", "done")
    say(api, alice)
    assert len(api.get("/api/session", headers=alice).json()["notes"]) == MAX_NOTES
    assert "note limit reached" in str(openai.requests[-1]["messages"])
