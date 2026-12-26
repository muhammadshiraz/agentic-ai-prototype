"""Evals for the demo. Run from backend/.

python evals/run.py          Retrieval only. No API key, no cost. Runs in CI.
python evals/run.py --live   Sends all 40 questions to the model. Needs OPENAI_API_KEY.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from retrieval import Retriever  # noqa: E402

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
K = 4


def retrieval(minimum: int) -> bool:
    retriever = Retriever()
    hits, reciprocal = 0, 0.0
    for case in CASES["answerable"]:
        ids = [c.id for c in retriever.search(case["q"], K)]
        rank = next((i for i, chunk_id in enumerate(ids, 1) if chunk_id in case["expect"]), None)
        hits += rank is not None
        reciprocal += 1 / rank if rank else 0
        if not rank:
            print(f"MISS  {case['q']}\n      got {ids}")
    total = len(CASES["answerable"])
    print(f"Retrieval ({retriever.mode}): right passage in top {K} for {hits}/{total}, MRR {reciprocal / total:.2f}")
    return hits >= minimum


def live() -> bool:
    from openai import OpenAI

    from agent import Agent
    from settings import load_settings
    from store import Store

    settings = load_settings()
    if not settings.openai_api_key:
        sys.exit("OPENAI_API_KEY is not set.")
    client = OpenAI(api_key=settings.openai_api_key, timeout=60)

    def embed(text: str) -> list[float]:
        return client.embeddings.create(model=settings.embedding_model, input=[text]).data[0].embedding

    retriever = Retriever(embed=embed, embedding_model=settings.embedding_model)
    passed = {"answered from the right source": 0, "refused when it should": 0}
    tokens = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = Store(str(Path(folder) / "evals.db"), 3600)
        agent = Agent(client, settings.openai_model, retriever, store, lambda: True)
        cases = [(c["q"], c["expect"]) for c in CASES["answerable"]] + [(q, None) for q in CASES["refuse"]]
        for question, expect in cases:
            try:
                turn = agent.run(store.open_session(store.create_session()), question)
            except Exception as error:
                print(f"ERROR {question}: {type(error).__name__}")
                continue
            tokens += turn.tokens
            if expect is None:
                ok, label = turn.reply.kind == "not_found", "refused when it should"
            else:
                ok, label = bool(set(turn.reply.citations) & set(expect)), "answered from the right source"
            passed[label] += ok
            if not ok:
                print(f"FAIL  {question}\n      {turn.reply.kind}: {turn.reply.text[:200]}")
    answerable, refuse = len(CASES["answerable"]), len(CASES["refuse"])
    right, refused = passed.values()
    print(f"Live ({settings.openai_model}, {retriever.mode}): right source {right}/{answerable}, ", end="")
    print(f"refused {refused}/{refuse}, {tokens} tokens")
    return right == answerable and refused == refuse


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--min-hits", type=int, default=0, help="fail if retrieval finds fewer than this")
    options = parser.parse_args()
    sys.exit(0 if (live() if options.live else retrieval(options.min_hits)) else 1)
