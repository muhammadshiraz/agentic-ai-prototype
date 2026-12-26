import pytest


def test_chat_rate_limit_is_per_session(make_client, openai):
    api = make_client(chats_per_minute=2)
    first, second = ({"Authorization": f"Bearer {api.post('/api/session').json()['token']}"} for _ in range(2))
    codes = []
    for headers in (first, first, first, second):
        openai.script.clear()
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
    assert api.post("/api/chat", json={"message": "two"}, headers=headers).status_code == 429
    assert len(openai.requests) == 2


@pytest.mark.parametrize("message", ["", "   ", "x" * 1001])
def test_message_size_is_checked_before_the_model_is_called(api, visitor, openai, message):
    assert api.post("/api/chat", json={"message": message}, headers=visitor()).status_code == 422
    assert openai.requests == []


@pytest.mark.parametrize("origin, allowed", [("https://site.example", True), ("https://evil.example", False)])
def test_only_listed_origins_may_call_the_api(api, origin, allowed):
    response = api.options("/api/chat", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed


def test_health_works_without_a_key_and_chat_says_so(make_client):
    api = make_client(client=None)
    health = api.get("/").json()
    assert health["chat_available"] is False and health["passages"] > 50
    headers = {"Authorization": f"Bearer {api.post('/api/session').json()['token']}"}
    assert api.post("/api/chat", json={"message": "hi"}, headers=headers).status_code == 503
