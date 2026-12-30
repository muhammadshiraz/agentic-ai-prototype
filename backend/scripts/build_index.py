"""Embed the knowledge base with OpenAI and write knowledge_index.json.

Run from backend/ with OPENAI_API_KEY set:  python scripts/build_index.py
Costs a few thousand embedding tokens. Rerun whenever knowledge/ changes.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from openai import OpenAI  # noqa: E402

from retrieval import INDEX_PATH, embedding_input, fingerprint, load_chunks  # noqa: E402
from settings import load_settings  # noqa: E402

settings = load_settings()
if not settings.openai_api_key:
    sys.exit("OPENAI_API_KEY is not set.")
chunks = load_chunks()
response = OpenAI(api_key=settings.openai_api_key).embeddings.create(
    model=settings.embedding_model, input=[embedding_input(c) for c in chunks]
)
vectors = [[round(x, 6) for x in item.embedding] for item in response.data]
INDEX_PATH.write_text(
    json.dumps({"model": settings.embedding_model, "fingerprint": fingerprint(chunks), "vectors": vectors}),
    encoding="utf-8",
)
print(f"Embedded {len(chunks)} chunks into {INDEX_PATH.name}")
