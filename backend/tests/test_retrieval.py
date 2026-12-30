import json

from retrieval import Chunk, Retriever, expand, fingerprint, load_chunks, tokenize


def make_chunks():
    texts = ["the boat has a captain", "invoices and payment terms", "a vessel with crew"]
    return [Chunk(f"d#{i}", "d", "Doc", f"Part {i}", "https://x", t) for i, t in enumerate(texts)]


def write_index(path, chunks, model="m", mark=None):
    vectors = [[1.0, 0.0], [0.0, 1.0], [0.9, 0.1]]
    path.write_text(json.dumps({"model": model, "fingerprint": mark or fingerprint(chunks), "vectors": vectors}))


def test_every_passage_has_a_unique_id_and_text():
    chunks = load_chunks()
    assert len({c.id for c in chunks}) == len(chunks)
    assert all(c.text and c.url.startswith("https://github.com/") for c in chunks)


def test_contact_details_are_not_in_the_knowledge_base():
    text = " ".join(c.text for c in load_chunks())
    assert "@gmail" not in text and "+92" not in text


def test_no_shared_words_returns_nothing():
    assert Retriever(make_chunks()).search("zebra") == []


def test_embeddings_find_what_keywords_miss(tmp_path):
    chunks = make_chunks()
    write_index(tmp_path / "i.json", chunks)
    keywords = Retriever(chunks)
    hybrid = Retriever(chunks, lambda _: [1.0, 0.0], "m", tmp_path / "i.json")
    assert hybrid.mode == "hybrid"
    assert "d#2" not in [c.id for c in keywords.search("boat")]
    assert [c.id for c in hybrid.search("boat")][:2] == ["d#0", "d#2"]


def test_keywords_only_never_calls_the_embeddings_api(tmp_path):
    chunks = make_chunks()
    write_index(tmp_path / "i.json", chunks)
    calls = []
    hybrid = Retriever(chunks, lambda q: calls.append(q) or [1.0, 0.0], "m", tmp_path / "i.json")
    assert [c.id for c in hybrid.search("boat", keywords_only=True)] == ["d#0"]
    assert calls == []


def test_stale_index_is_ignored(tmp_path):
    chunks = make_chunks()
    for model, mark in (("m", "old"), ("other-model", None)):
        write_index(tmp_path / "i.json", chunks, model, mark)
        assert Retriever(chunks, lambda _: [1.0, 0.0], "m", tmp_path / "i.json").mode == "bm25"


def test_embedding_outage_falls_back_to_keywords(tmp_path):
    chunks = make_chunks()
    write_index(tmp_path / "i.json", chunks)

    def broken(_):
        raise TimeoutError

    assert [c.id for c in Retriever(chunks, broken, "m", tmp_path / "i.json").search("boat")] == ["d#0"]


def test_synonyms_count_for_less_than_the_visitors_own_words():
    weights = expand(tokenize("job"))
    assert weights["job"] == 1.0
    assert 0 < weights[tokenize("role")[0]] < 1.0


def test_synonym_finds_a_passage_that_shares_no_words():
    chunks = make_chunks() + [Chunk("d#role", "d", "Doc", "Duties", "https://x", "Role: engineer")]
    assert [c.id for c in Retriever(chunks).search("job")] == ["d#role"]
