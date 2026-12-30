"""What must hold when several servers share one database."""
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from store import MAX_NOTES


def start(api):
    return {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}


def say(api, headers, message="hello"):
    return api.post("/api/chat", json={"message": message}, headers=headers)


def test_health_names_the_storage_in_use(api, database_url):
    assert api.get("/").json()["storage"] == ("postgres" if database_url else "sqlite")


def test_a_conversation_continues_on_another_server(make_client, openai):
    first, second = make_client(), make_client()
    alice, bob = start(first), start(first)
    openai.tool("save_note", key="colour", value="blue")
    openai.reply("chat", "Saved.")
    assert say(first, alice, "My colour is blue").status_code == 200
    openai.no_tool()
    openai.reply("chat", "Blue.")
    assert say(second, alice, "What is it?").status_code == 200
    assert "My colour is blue" in str(openai.requests[2]["messages"])
    assert second.get("/api/session", headers=alice).json()["notes"] == {"colour": "blue"}
    assert second.get("/api/session", headers=bob).json() == {"notes": {}, "traces": []}
    assert second.delete("/api/session", headers=alice).status_code == 204
    assert first.get("/api/session", headers=alice).status_code == 401


def test_the_daily_limit_covers_all_servers(make_client, openai):
    first, second = (make_client(model_calls_per_day=2) for _ in range(2))
    openai.no_tool()
    openai.reply("chat", "hi")
    assert say(first, start(first)).json()["kind"] == "chat"
    assert say(second, start(second)).json()["kind"] == "search"
    assert len(openai.requests) == 2


def meanwhile(store, lock, insert, action):
    """Run action on another server while this one is halfway through adding a row."""
    with ThreadPoolExecutor(1) as thread:
        with store._locked(lock) as db:
            db.execute(*insert)
            other = thread.submit(action)
            time.sleep(0.5)
            waited = not other.done()
        return waited, other.result()


def test_two_servers_cannot_both_use_the_last_place_in_a_limit(make_client):
    first, second = (make_client().app.state.store for _ in range(2))
    assert second.allow("bucket", 2, 60)
    insert = ("INSERT INTO hits VALUES (?, ?)", ("bucket", time.time()))
    assert meanwhile(first, "hits:bucket", insert, lambda: second.allow("bucket", 2, 60)) == (True, False)


def test_two_servers_cannot_both_save_the_last_note(make_client):
    first, second = (make_client().app.state.store for _ in range(2))
    session = second.open_session(second.create_session())
    for n in range(MAX_NOTES - 1):
        assert second.save_note(session, f"k{n}", "v")
    insert = ("INSERT INTO notes VALUES (?, ?, ?)", (session, "last", "v"))
    assert meanwhile(first, f"notes:{session}", insert, lambda: second.save_note(session, "extra", "v")) == (True, False)
    assert len(first.notes(session)) == MAX_NOTES


def test_expired_data_is_erased_when_someone_starts_a_session(make_client, stored):
    api = make_client(session_ttl_seconds=1)
    store = api.app.state.store
    old = store.open_session(store.create_session())
    store.add_turn(old, "private question", "answer")
    store.save_note(old, "k", "v")
    time.sleep(1.1)
    start(api)
    rows = stored(api)
    assert len(rows["sessions"]) == 1 and not rows["turns"] and not rows["notes"]


def test_a_nul_character_does_not_break_chat(api, visitor, openai):
    openai.no_tool()
    openai.reply("chat", "fine\0")
    assert say(api, visitor(), "a\0b").status_code == 200


def test_an_unreachable_database_is_reported_clearly(make_client, caplog):
    api = make_client(database_url="postgresql://user:hunter2@127.0.0.1:1/none")
    api.app.state.store.pool.timeout = 1
    assert api.get("/").status_code == 200
    response = api.post("/api/session", headers={"Origin": "https://site.example"})
    assert response.status_code == 503 and "storage" in response.json()["detail"]
    # Without this header the browser would hide the message from the page.
    assert response.headers["access-control-allow-origin"] == "https://site.example"
    assert "storage failed" in caplog.text and "hunter2" not in caplog.text


def test_dropped_connections_are_replaced(make_client, database_url):
    if not database_url:
        pytest.skip("SQLite has no connections to lose")
    store = make_client().app.state.store
    token = store.create_session()
    with pytest.raises(Exception):
        with store._db() as db:
            db.execute("SELECT pg_terminate_backend(pg_backend_pid())")
    assert store.open_session(token)
    # Now cut an idle connection, as a database does when it goes to sleep.
    with store._db() as one, store._db() as two:
        two.execute(
            "SELECT pg_terminate_backend(?)", (one.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"],)
        )
    assert store.open_session(token) and store.open_session(token)
