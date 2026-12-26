import logging
import sqlite3
import time
from typing import Annotated, Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    NotFoundError,
    OpenAI,
    OpenAIError,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import BaseModel, StringConstraints

from agent import Agent, AgentError, BudgetExceeded, Reply, Turn
from retrieval import Retriever
from settings import Settings, load_settings
from store import Store, digest

log = logging.getLogger("agent")
bearer = HTTPBearer(auto_error=False)
DAY = 86400


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def why_unavailable(error: Exception) -> tuple[Optional[str], str]:
    """Return a reason for the visitor and a hint for the server log.

    The reason is None when OpenAI is working but this one reply failed.
    """
    if isinstance(error, RateLimitError):
        if "insufficient_quota" in (error.type, error.code):
            return (
                "AI answers are off because the server's OpenAI account is out of credit.",
                "Add credit at https://platform.openai.com/settings/organization/billing/",
            )
        return "OpenAI is limiting requests right now.", "OpenAI rate limit reached."
    if isinstance(error, (AuthenticationError, PermissionDeniedError)):
        return "AI answers are off because OpenAI rejected the server's API key.", "Check OPENAI_API_KEY."
    if isinstance(error, NotFoundError):
        return "AI answers are off because the configured model was not found.", "Check OPENAI_MODEL."
    if isinstance(error, (APIConnectionError, InternalServerError)):  # Includes timeouts.
        return "The server could not get a response from OpenAI.", "Check the network and https://status.openai.com/"
    return None, ""


def create_app(settings: Optional[Settings] = None, client: Any = None) -> FastAPI:
    settings = settings or load_settings()
    store = Store(settings.db_path, settings.session_ttl_seconds)
    if client is None and settings.openai_api_key:
        client = OpenAI(api_key=settings.openai_api_key, timeout=30, max_retries=1)

    def embed(text: str) -> list[float]:
        return client.embeddings.create(model=settings.embedding_model, input=[text]).data[0].embedding

    retriever = Retriever(embed=embed if client else None, embedding_model=settings.embedding_model)

    def take_budget() -> bool:
        return store.allow("model-calls", settings.model_calls_per_day, DAY)

    agent = Agent(client, settings.openai_model, retriever, store, take_budget)

    app = FastAPI(title="Agentic AI Prototype API", version="2.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def current_session(credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> str:
        session = store.open_session(credentials.credentials) if credentials else None
        if not session:
            raise HTTPException(401, "Your session is missing or has expired.", {"WWW-Authenticate": "Bearer"})
        return session

    Session = Annotated[str, Depends(current_session)]

    def client_address(request: Request) -> str:
        forwarded = request.headers.get("x-real-ip") if settings.trust_proxy else None
        return forwarded or (request.client.host if request.client else "unknown")

    @app.get("/")
    def health():
        return {
            "status": "ok",
            "version": app.version,
            "chat_available": client is not None,
            "retrieval": retriever.mode,
            "passages": len(retriever.chunks),
        }

    @app.post("/api/session", status_code=201)
    def start_session(request: Request):
        if not store.allow(f"ip:{digest(client_address(request))}", settings.sessions_per_hour, 3600):
            raise HTTPException(429, "Too many new sessions from this address. Try again later.")
        return {"token": store.create_session(), "expires_in": settings.session_ttl_seconds}

    @app.get("/api/session")
    def read_session(session: Session):
        return {"notes": store.notes(session), "traces": store.traces(session)}

    @app.delete("/api/session", status_code=204)
    def end_session(session: Session):
        store.delete_session(session)

    def search_only(message: str, reason: str) -> Turn:
        """Answer with matching passages instead of the model. Makes no OpenAI calls."""
        sources = retriever.search(message, keywords_only=True)
        found = "These passages match your words best." if sources else "No passages match your words."
        return Turn(Reply(kind="search", text=f"{reason} {found}", citations=[]), sources, ["search_knowledge"])

    def answer(session: str, message: str) -> Turn:
        if client is None:
            return search_only(message, "AI answers are off because the server has no OpenAI API key.")
        try:
            return agent.run(session, message)
        except BudgetExceeded:
            return search_only(message, "The demo has reached its daily limit for AI answers.")
        except (OpenAIError, AgentError) as error:
            reason, hint = why_unavailable(error)
            # Never log the error's own text: it can echo the visitor's message.
            log.error("chat failed: %s (%s). %s", type(error).__name__, getattr(error, "code", None), hint)
            if reason is None:
                raise HTTPException(502, "The model could not produce a reply. Please try again.")
            return search_only(message, reason)

    @app.post("/api/chat")
    def chat(body: ChatRequest, session: Session):
        if not store.allow(f"chat:{session}", settings.chats_per_minute, 60):
            raise HTTPException(429, "You're sending messages too quickly. Wait a minute and try again.")
        started = time.perf_counter()
        try:
            turn = answer(session, body.message)
            ms = round((time.perf_counter() - started) * 1000)
            store.add_trace(session, turn.reply.kind, ms, turn.model_calls, turn.tokens, turn.tools)
        except sqlite3.IntegrityError:
            # The visitor deleted the session while we were answering.
            raise HTTPException(401, "Your session is missing or has expired.")
        return {
            "kind": turn.reply.kind,
            "response": turn.reply.text,
            "sources": [
                {"id": s.id, "title": s.title, "heading": s.heading, "url": s.url, "text": s.text}
                for s in turn.sources
            ],
            "tools": turn.tools,
        }

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
