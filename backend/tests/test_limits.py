import pytest


def test_chat_rate_limit_is_per_session(make_client, openai):
    api = make_client(chats_per_minute=2)
    first, second = ({"Authorization": f"Bearer {api.post('/api/session').json()['token']}"} for _ in range(2))
    codes = []
    for headers in (first, first, first, second):
        openai.script.clear()
        openai.no_tool()
        openai.reply("chat", "hi")
        codes.append(api.post("/api/chat", json={"message": "hi"}, headers=headers).status_code)
    assert codes == [200, 200, 429, 200]


def test_new_sessions_are_limited_and_the_header_cannot_be_forged(make_client):
    api = make_client(sessions_per_hour=2)
    codes = [api.post("/api/session", headers={"X-Real-IP": f"10.0.0.{n}"}).status_code for n in range(3)]
    assert codes == [201, 201, 429]


def test_daily_model_budget_counts_every_call(make_client, openai):
    api = make_client(model_calls_per_day=2)
    headers = {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}
    openai.tool("search_knowledge", query="yacht")
    openai.reply("not_found", "")
    assert api.post("/api/chat", json={"message": "one"}, headers=headers).status_code == 200
    # Over budget, chat falls back to search and OpenAI is not called again.
    over = api.post("/api/chat", json={"message": "yacht booking"}, headers=headers).json()
    assert over["kind"] == "search" and over["sources"]
    assert "daily limit" in over["response"]
    assert len(openai.requests) == 2


@pytest.mark.parametrize("message", ["", "   ", "x" * 1001])
def test_message_size_is_checked_before_the_model_is_called(api, visitor, openai, message):
    assert api.post("/api/chat", json={"message": message}, headers=visitor()).status_code == 422
    assert openai.requests == []


@pytest.mark.parametrize("origin, allowed", [("https://site.example", True), ("https://evil.example", False)])
def test_only_listed_origins_may_call_the_api(api, origin, allowed):
    response = api.options("/api/chat", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed


def test_without_a_key_chat_returns_passages(make_client):
    api = make_client(client=None)
    health = api.get("/").json()
    assert health["chat_available"] is False and health["passages"] > 50
    headers = {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}

    def ask(message):
        return api.post("/api/chat", json={"message": message}, headers=headers).json()

    body = ask("Which driver safety violations does Pasban track?")
    assert body["kind"] == "search"
    assert "no AI key" in body["response"]
    assert "pasban-fleet#core-product-features-driver-safety" in [s["id"] for s in body["sources"]]
    nothing = ask("zebra xylophone")
    assert nothing["sources"] == [] and "No passages" in nothing["response"]
    traces = api.get("/api/session", headers=headers).json()["traces"]
    assert [(t["kind"], t["model_calls"]) for t in traces] == [("search", 0), ("search", 0)]


def test_search_only_is_still_rate_limited(make_client):
    api = make_client(client=None, chats_per_minute=1)
    headers = {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}
    codes = [api.post("/api/chat", json={"message": "yacht"}, headers=headers).status_code for _ in range(2)]
    assert codes == [200, 429]
