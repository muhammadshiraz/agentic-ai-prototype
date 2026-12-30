"""Connect to Groq or OpenAI. Both speak the OpenAI chat API."""
from dataclasses import dataclass
from typing import Any, Callable, Optional

from openai import OpenAI

from settings import Settings


@dataclass
class Provider:
    name: str
    client: Any
    model: str
    reasoning_effort: str
    billing_url: str
    status_url: str
    embed: Optional[Callable[[str], list[float]]] = None


def connect(settings: Settings, timeout: float = 30, max_retries: Optional[int] = None) -> Optional[Provider]:
    """Use Groq when GROQ_API_KEY is set, otherwise OpenAI, otherwise nothing."""
    if settings.groq_api_key:
        return Provider(
            name="Groq",
            # No retries by default: Groq can ask for a long wait, and a visitor
            # is better served by search results straight away.
            client=OpenAI(
                api_key=settings.groq_api_key,
                base_url="https://api.groq.com/openai/v1",
                timeout=timeout,
                max_retries=0 if max_retries is None else max_retries,
            ),
            model=settings.groq_model,
            reasoning_effort="low",  # gpt-oss cannot turn reasoning off.
            billing_url="https://console.groq.com/settings/billing",
            status_url="https://groqstatus.com/",
        )
    if settings.openai_api_key:
        client = OpenAI(
            api_key=settings.openai_api_key,
            base_url="https://api.openai.com/v1",
            timeout=timeout,
            max_retries=1 if max_retries is None else max_retries,
        )

        def embed(text: str) -> list[float]:
            return client.embeddings.create(model=settings.embedding_model, input=[text]).data[0].embedding

        return Provider(
            name="OpenAI",
            client=client,
            model=settings.openai_model,
            reasoning_effort="none",
            billing_url="https://platform.openai.com/settings/organization/billing/",
            status_url="https://status.openai.com/",
            embed=embed,
        )
    return None
