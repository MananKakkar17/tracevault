"""Keyword vectors: codes stay findable, and scoring behaves like BM25."""

from tracevault.indexing.sparse import SparseEncoder, term_index, tokenize


def test_words_are_lowercased_and_stopwords_dropped():
    assert tokenize("The Leave Policy is for all staff") == ["leave", "policy", "all", "staff"]


def test_a_code_is_kept_whole_and_as_its_parts():
    tokens = tokenize("See standard SEC-STD-204 for details")
    assert "sec-std-204" in tokens
    assert {"sec", "std", "204"} <= set(tokens)


def test_numbers_with_commas_and_dotted_references_survive():
    assert "3,500" in tokenize("The cap is INR 3,500 per night")
    assert "a.5.15" in tokenize("ISO 27001 A.5.15 covers access control")
    assert "pt-2026-014" in tokenize("Finding PT-2026-014")


def test_ids_are_stable_and_vectors_are_sorted_and_unique():
    assert term_index("leave") == term_index("leave")
    vector = SparseEncoder().encode_document("leave leave policy policy leave")
    assert vector.indices == sorted(set(vector.indices))
    assert len(vector.indices) == len(vector.values) == 2


def weight_of(text: str, word: str) -> float:
    vector = SparseEncoder().encode_document(text)
    return dict(zip(vector.indices, vector.values, strict=True))[term_index(word)]


def test_repeating_a_word_helps_but_with_diminishing_returns():
    once = weight_of("alpha " + "filler " * 20, "alpha")
    five = weight_of("alpha " * 5 + "filler " * 16, "alpha")
    ten = weight_of("alpha " * 10 + "filler " * 11, "alpha")
    assert once < five < ten
    assert ten < 2 * five, "doubling the count must not double the weight"


def test_a_shorter_text_scores_a_matching_word_higher():
    assert weight_of("alpha beta", "alpha") > weight_of("alpha " + "word " * 80, "alpha")


def test_a_query_gives_each_distinct_word_weight_one():
    vector = SparseEncoder().encode_query("parental leave leave weeks")
    assert sorted(vector.values) == [1.0, 1.0, 1.0]
