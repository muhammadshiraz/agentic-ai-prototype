"""Retrieval over the Markdown files in knowledge/.

BM25 always runs and needs no API key. If knowledge_index.json exists and matches
the current files, embedding results are combined with it by reciprocal rank fusion.
"""
import hashlib
import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
INDEX_PATH = BASE_DIR / "knowledge_index.json"
MAX_CHUNK_CHARS = 1500

STOPWORDS = frozenset(
    "a an and any are as at be by can did do does for from had has have he her his how i in into is it its "
    "me my of on or our she so than that the their them there these they this to us was we were what when "
    "where which who whom why will with would you your about".split()
)

# Words visitors use, and the words the documents use for the same thing. Each line
# works in every direction. A match through this table counts for less than the word itself.
SYNONYMS = """
job role position title responsibility
master msc degree graduate study university education
paper article publication research
framework library stack technology tool
language typescript javascript python
database mongodb storage
login authentication signin access
phone mobile ios android iphone
driver driving
dangerous unsafe risk safety violation
map tracking gps location
balance value amount
private hide privacy
price pricing cost
discount coupon sale
google seo search
speed performance fast
error failure fail
test quiz exam
license rights permission reuse
employee staff team
experience career since
live based location remote
payment billing subscription
chart graph visualization
"""
SYNONYM_WEIGHT = 0.4
RESULTS = 6


@dataclass(frozen=True)
class Chunk:
    id: str
    doc: str
    title: str
    heading: str
    url: str
    text: str


def _stem(word: str) -> str:
    for suffix, keep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            return (word[: -len(suffix)] + keep).rstrip("e")
    return word.rstrip("e") if len(word) > 3 else word


def tokenize(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


def _synonym_table() -> dict[str, set[str]]:
    table: dict[str, set[str]] = {}
    for line in SYNONYMS.strip().splitlines():
        group = set(tokenize(line))
        for word in group:
            table.setdefault(word, set()).update(group - {word})
    return table


_SYNONYMS = _synonym_table()


def expand(query: list[str]) -> dict[str, float]:
    """Give each query word full weight and its synonyms a lower one."""
    weights = {s: SYNONYM_WEIGHT for word in query for s in _SYNONYMS.get(word, ())}
    return weights | {word: 1.0 for word in query}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def _split_long(text: str) -> list[str]:
    parts, current = [], ""
    for line in text.splitlines():
        if current and len(current) + len(line) > MAX_CHUNK_CHARS:
            parts.append(current.strip())
            current = ""
        current += line + "\n"
    return [p for p in parts + [current.strip()] if p]


def load_chunks(directory: Path = KNOWLEDGE_DIR) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(directory.glob("*.md")):
        _, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
        meta = dict(line.split(": ", 1) for line in header.strip().splitlines())
        seen: Counter = Counter()
        parent = ""
        # Split before every heading, keeping the heading with its text.
        for section in re.split(r"(?m)^(?=#{1,4} )", body):
            match = re.match(r"(#{1,4}) (.*)\n?", section)
            heading, text = (match[2].strip(), section[match.end():]) if match else ("Overview", section)
            if match and len(match[1]) <= 2:
                parent = heading
            elif match and parent:
                heading = f"{parent} > {heading}"
            if len(tokenize(text)) < 5:
                continue
            for part in _split_long(text.strip()):
                slug = _slug(heading)
                seen[slug] += 1
                suffix = f"-{seen[slug]}" if seen[slug] > 1 else ""
                chunks.append(Chunk(f"{path.stem}#{slug}{suffix}", path.stem, meta["title"], heading, meta["url"], part))
    return chunks


def fingerprint(chunks: list[Chunk]) -> str:
    return hashlib.sha256(json.dumps([[c.id, c.text] for c in chunks]).encode()).hexdigest()


def embedding_input(chunk: Chunk) -> str:
    return f"{chunk.title}\n{chunk.heading}\n{chunk.text}"


class BM25:
    def __init__(self, documents: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.counts = [Counter(d) for d in documents]
        self.lengths = [len(d) for d in documents]
        self.average = sum(self.lengths) / max(len(documents), 1) or 1.0
        frequency = Counter(term for counts in self.counts for term in counts)
        self.idf = {t: math.log(1 + (len(documents) - n + 0.5) / (n + 0.5)) for t, n in frequency.items()}

    def rank(self, query: dict[str, float]) -> list[int]:
        scores = []
        for i, counts in enumerate(self.counts):
            norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / self.average)
            score = sum(
                weight * self.idf[t] * counts[t] * (self.k1 + 1) / (counts[t] + norm)
                for t, weight in query.items()
                if t in counts
            )
            if score > 0:
                scores.append((score, i))
        return [i for _, i in sorted(scores, key=lambda s: (-s[0], s[1]))]


class Retriever:
    def __init__(
        self,
        chunks: Optional[list[Chunk]] = None,
        embed: Optional[Callable[[str], list[float]]] = None,
        embedding_model: str = "",
        index_path: Path = INDEX_PATH,
    ):
        self.chunks = load_chunks() if chunks is None else chunks
        self.bm25 = BM25([tokenize(f"{c.title} {c.heading} {c.text}") for c in self.chunks])
        self.embed = embed
        self.vectors = self._load_vectors(index_path, embedding_model) if embed else None

    @property
    def mode(self) -> str:
        return "hybrid" if self.vectors else "bm25"

    def _load_vectors(self, path: Path, model: str) -> Optional[list[list[float]]]:
        if not path.exists():
            return None
        index = json.loads(path.read_text(encoding="utf-8"))
        if index["fingerprint"] != fingerprint(self.chunks) or index["model"] != model:
            log.warning("knowledge_index.json is out of date; using BM25 only. Run scripts/build_index.py.")
            return None
        return index["vectors"]

    def _rank_by_meaning(self, query: str) -> list[int]:
        try:
            q = self.embed(query)
        except Exception as error:
            log.warning("Query embedding failed (%s); using BM25 only.", type(error).__name__)
            return []
        # OpenAI embeddings are unit length, so the dot product is the cosine.
        scores = [sum(a * b for a, b in zip(q, v)) for v in self.vectors]
        return sorted(range(len(scores)), key=lambda i: -scores[i])[:20]

    def outline(self) -> str:
        """List each document's sections, so a model can search in the documents' own words."""
        sections: dict[str, dict[str, None]] = {}
        for c in self.chunks:
            sections.setdefault(c.title, {})[c.heading.split(" > ")[0]] = None
        return "\n".join(f"- {title}: {', '.join(names)}" for title, names in sections.items())

    def search(self, query: str, k: int = RESULTS, keywords_only: bool = False) -> list[Chunk]:
        rankings = [self.bm25.rank(expand(tokenize(query)))[:20]]
        if self.vectors and not keywords_only:
            rankings.append(self._rank_by_meaning(query))
        fused: Counter = Counter()
        for ranking in rankings:
            for position, i in enumerate(ranking):
                fused[i] += 1 / (60 + position)
        return [self.chunks[i] for i, _ in sorted(fused.items(), key=lambda s: (-s[1], s[0]))[:k]]
