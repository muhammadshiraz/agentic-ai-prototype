import logging
import os
import time
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    NotFoundError,
    OpenAIError,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import BaseModel, StringConstraints

from agent import Agent, AgentError, BudgetExceeded, Reply, Turn
from providers import Provider, connect
from retrieval import Retriever
from settings import Settings, load_settings
from store import DAY, SessionGone, StorageUnavailable, digest, open_store

log = logging.getLogger("agent")
bearer = HTTPBearer(auto_error=False)


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def why_unavailable(error: Exception, provider: Provider) -> tuple[Optional[str], str]:
    """Return a reason for the visitor and a hint for the server log.

    The reason is None when the provider is working but this one reply failed.
    """
    name, prefix = provider.name, provider.name.upper()
    if isinstance(error, RateLimitError):
        if "insufficient_quota" in (error.type, error.code):
            return (
                f"AI answers are off because the server's {name} account is out of credit.",
                f"Add credit at {provider.billing_url}",
            )
        return f"The {name} request limit has been reached for now.", f"{name} rate limit reached."
    if isinstance(error, (AuthenticationError, PermissionDeniedError)):
        return f"AI answers are off because {name} rejected the server's API key.", f"Check {prefix}_API_KEY."
    if isinstance(error, NotFoundError):
        return "AI answers are off because the configured model was not found.", f"Check {prefix}_MODEL."
    if isinstance(error, (APIConnectionError, InternalServerError)):  # Includes timeouts.
        return f"The server could not get a response from {name}.", f"Check the network and {provider.status_url}"
    return None, ""


def create_app(settings: Optional[Settings] = None, provider: Optional[Provider] = None) -> FastAPI:
    settings = settings or load_settings()
    provider = provider or connect(settings)
    store = open_store(settings.database_url, settings.db_path, settings.session_ttl_seconds)
    if os.getenv("VERCEL") and not settings.database_url:
        log.warning("DATABASE_URL is not set, so each server instance keeps its own sessions and limits.")
    retriever = Retriever(embed=provider.embed if provider else None, embedding_model=settings.embedding_model)

    def take_budget() -> bool:
        return store.allow("model-calls", settings.model_calls_per_day, DAY)

    agent = Agent(provider, retriever, store, take_budget) if provider else None

    app = FastAPI(title="Agentic AI Prototype API", version="2.0.0")
    app.state.store = store
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(StorageUnavailable)
    def storage_unavailable(_: Request, error: StorageUnavailable):
        log.error("storage failed: %s. Check DATABASE_URL and the database's status page.", error)
        return JSONResponse({"detail": "The server can't reach its storage. Please try again in a minute."}, 503)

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
            "chat_available": provider is not None,
            "provider": provider.name if provider else None,
            "retrieval": retriever.mode,
            "storage": store.kind,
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
        """Answer with matching passages instead of the model. Calls no AI service."""
        sources = retriever.search(message, keywords_only=True)
        found = "These passages match your words best." if sources else "No passages match your words."
        return Turn(Reply(kind="search", text=f"{reason} {found}", citations=[]), sources, ["search_knowledge"])

    def answer(session: str, message: str) -> Turn:
        if agent is None:
            return search_only(message, "AI answers are off because the server has no AI key.")
        try:
            return agent.run(session, message)
        except BudgetExceeded:
            return search_only(message, "The demo has reached its daily limit for AI answers.")
        except (OpenAIError, AgentError) as error:
            reason, hint = why_unavailable(error, provider)
            # Never log a provider's error text: it can echo the visitor's message.
            detail = str(error) if isinstance(error, AgentError) else getattr(error, "code", None)
            log.error("chat failed: %s (%s). %s", type(error).__name__, detail, hint)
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
        except SessionGone:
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
