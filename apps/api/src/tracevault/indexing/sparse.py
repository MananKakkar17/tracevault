"""Keyword (BM25-style) vectors.

Dense vectors capture meaning; keyword vectors catch exact words and codes such as
"SEC-STD-204" or "PT-2026-014" that meaning-based search often misses. Qdrant
supplies the IDF part of BM25 (rare words count more) at search time; this module
computes the term-frequency part. The same code runs at ingestion and at query time.
"""

import hashlib
import re
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+(?:[-./,:][a-z0-9]+)*")
_SPLIT = re.compile(r"[-./,:]")
STOPWORDS = frozenset(
    "a an and are as at be by for from in is it of on or that the this to was were with".split()
)


@dataclass(frozen=True)
class SparseVec:
    indices: list[int]
    values: list[float]


def tokenize(text: str) -> list[str]:
    """Lower-cased words. A code like 'sec-std-204' is kept whole AND as its parts."""
    tokens: list[str] = []
    for match in _TOKEN.finditer(text.lower()):
        word = match.group()
        parts = _SPLIT.split(word)
        if len(parts) > 1:
            tokens.append(word)
        tokens.extend(parts)
    return [token for token in tokens if token and token not in STOPWORDS]


def term_index(token: str) -> int:
    """Stable 32-bit id for a word (Qdrant sparse vectors are indexed by integers)."""
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest(), "big")


class SparseEncoder:
    def __init__(self, k1: float = 1.2, b: float = 0.75, average_length: float = 100.0) -> None:
        self.k1 = k1
        self.b = b
        self.average_length = average_length

    def encode_document(self, text: str) -> SparseVec:
        tokens = tokenize(text)
        counts: dict[int, int] = {}
        for token in tokens:
            index = term_index(token)
            counts[index] = counts.get(index, 0) + 1
        length_factor = 1 - self.b + self.b * len(tokens) / self.average_length
        weights = {
            index: tf * (self.k1 + 1) / (tf + self.k1 * length_factor)
            for index, tf in counts.items()
        }
        return self._as_vector(weights)

    def encode_query(self, text: str) -> SparseVec:
        return self._as_vector({term_index(token): 1.0 for token in tokenize(text)})

    @staticmethod
    def _as_vector(weights: dict[int, float]) -> SparseVec:
        indices = sorted(weights)
        return SparseVec(indices=indices, values=[round(weights[i], 6) for i in indices])
