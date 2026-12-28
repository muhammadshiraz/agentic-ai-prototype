"""Evals for the demo. Run from backend/.

python evals/run.py          Retrieval only. No API key, no cost. Runs in CI.
python evals/run.py --live   Sends all 40 questions to the model. Needs GROQ_API_KEY or OPENAI_API_KEY.
                             Takes about 15 minutes on Groq's free plan and most of its daily limit.
                             Run it again to continue if a limit cuts it short.
"""
import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from retrieval import RESULTS, SYNONYMS, Retriever, fingerprint  # noqa: E402

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
PROGRESS = Path(__file__).parent.parent / "data" / "live-evals.json"
# Written after the main questions, to see whether search changes help on new wording.
CHECK = json.loads((Path(__file__).parent / "check.json").read_text(encoding="utf-8"))


def retrieval(minimum: int) -> bool:
    retriever = Retriever()
    total = 0
    for name, cases in (("Main questions", CASES["answerable"]), ("Check questions", CHECK)):
        hits, reciprocal = 0, 0.0
        for case in cases:
            ids = [c.id for c in retriever.search(case["q"])]
            rank = next((i for i, chunk_id in enumerate(ids, 1) if chunk_id in case["expect"]), None)
            hits += rank is not None
            reciprocal += 1 / rank if rank else 0
            if not rank:
                print(f"MISS  {case['q']}\n      got {ids}")
        total += hits
        print(f"{name} ({retriever.mode}): right passage in top {RESULTS} for {hits}/{len(cases)}, ", end="")
        print(f"MRR {reciprocal / len(cases):.2f}")
    return total >= minimum


def live(fresh: bool) -> bool:
    from openai import RateLimitError

    from agent import SYSTEM_PROMPT, Agent, tool_schemas
    from providers import connect
    from settings import load_settings
    from store import Store

    settings = load_settings()
    # Retries wait as long as the provider asks, so per-minute limits do not count as failures.
    provider = connect(settings, timeout=60, max_retries=4)
    if not provider:
        sys.exit("Set GROQ_API_KEY or OPENAI_API_KEY in backend/.env first.")
    pause = 30 if provider.name == "Groq" else 0  # Groq's free plan allows 8,000 tokens a minute.
    retriever = Retriever(embed=provider.embed, embedding_model=settings.embedding_model)
    cases = [(c["q"], c["expect"]) for c in CASES["answerable"]] + [(q, None) for q in CASES["refuse"]]

    # Answers are saved as they arrive, so a run cut short by a daily limit can
    # continue later. Changing the model, prompt, tools, documents or questions
    # starts again, because mixed answers would not be one honest score.
    setup = [provider.model, retriever.mode, SYSTEM_PROMPT, SYNONYMS, RESULTS, tool_schemas(), fingerprint(retriever.chunks), cases]
    setup_id = hashlib.sha256(json.dumps(setup).encode()).hexdigest()
    saved = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {}
    if fresh or saved.get("setup") != setup_id:
        saved = {"setup": setup_id, "answers": {}}
    answers = saved["answers"]
    PROGRESS.parent.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = Store(str(Path(folder) / "evals.db"), 3600)
        agent = Agent(provider, retriever, store, lambda: True)
        asked = False
        for question, expect in cases:
            if question in answers:
                continue
            if asked:
                time.sleep(pause)
            asked = True
            try:
                turn = agent.run(store.open_session(store.create_session()), question)
            except RateLimitError as error:
                print(f"\nSTOPPED: {provider.name} limit reached ({error.code}). Run this again later to continue.")
                break
            except Exception as error:
                answers[question] = {"kind": "error", "text": f"{type(error).__name__}: {error}", "citations": [], "tokens": 0}
            else:
                answers[question] = {
                    "kind": turn.reply.kind,
                    "text": turn.reply.text,
                    "citations": turn.reply.citations,
                    "tokens": turn.tokens,
                    "calls": turn.model_calls,
                }
            PROGRESS.write_text(json.dumps(saved, indent=1), encoding="utf-8")
            print(f"{len(answers)}/{len(cases)} done", flush=True)

    right = refused = 0
    for question, expect in cases:
        got = answers.get(question)
        if not got:
            continue
        if expect is None:
            ok = got["kind"] == "not_found"
            refused += ok
        else:
            ok = bool(set(got["citations"]) & set(expect))
            right += ok
        if not ok:
            print(f"FAIL  {question}\n      {got['kind']}: {got['text'][:300]}\n      cited {got['citations']}")
    answerable = sum(1 for q, expect in cases if expect is not None and q in answers)
    refuse = len(answers) - answerable
    tokens = sum(a["tokens"] for a in answers.values())
    complete = len(answers) == len(cases)
    print(f"{'Live' if complete else 'INCOMPLETE'} ({provider.model} on {provider.name}, {retriever.mode}): ", end="")
    print(f"right source {right}/{answerable}, refused {refused}/{refuse}, {tokens} tokens")
    return complete and right == answerable and refused == refuse


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--fresh", action="store_true", help="ignore saved answers from an earlier live run")
    parser.add_argument("--min-hits", type=int, default=0, help="fail if search finds the right passage for fewer questions than this")
    options = parser.parse_args()
    sys.exit(0 if (live(options.fresh) if options.live else retrieval(options.min_hits)) else 1)
