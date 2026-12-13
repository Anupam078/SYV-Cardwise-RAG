"""Two lexical retrievers implemented from scratch with numpy (no black boxes).

BM25 - the classic search-engine ranking: rewards rare query words, saturates repeated words,
       normalises for document length. Great at exact terms ("co-payment", product names).
TF-IDF cosine - vector-space model over unigrams + bigrams; gives an absolute 0..1 similarity
       that we use as the relevance gate ("is anything in the corpus actually about this?").
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

from app.rag.text import bigrams, tokenize


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.4, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.toks = [tokenize(d) for d in docs]
        self.tf = [Counter(t) for t in self.toks]
        self.len = np.array([len(t) for t in self.toks], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 1.0
        df: Counter = Counter()
        for t in self.toks:
            df.update(set(t))
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def scores(self, query: str) -> np.ndarray:
        q = tokenize(query, expand=True)
        out = np.zeros(len(self.toks))
        for w in set(q):
            idf = self.idf.get(w)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(w)
                if f:
                    out[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return out


class TfidfIndex:
    def __init__(self, docs: list[str]) -> None:
        feats = [self._features(d) for d in docs]
        df: Counter = Counter()
        for f in feats:
            df.update(set(f))
        n = len(docs)
        self.vocab = {w: i for i, w in enumerate(sorted(df))}
        self.idf = np.zeros(len(self.vocab))
        for w, i in self.vocab.items():
            self.idf[i] = math.log((1 + n) / (1 + df[w])) + 1
        self.matrix = np.vstack([self._vec(f) for f in feats]) if docs else np.zeros((0, 0))

    @staticmethod
    def _features(text: str, expand: bool = False) -> list[str]:
        t = tokenize(text, expand=expand)
        return t + bigrams(t)

    def _vec(self, feats: list[str]) -> np.ndarray:
        v = np.zeros(len(self.vocab))
        for w, c in Counter(feats).items():
            i = self.vocab.get(w)
            if i is not None:
                v[i] = (1 + math.log(c)) * self.idf[i]  # sublinear tf
        norm = np.linalg.norm(v)
        return v / norm if norm else v

    def scores(self, query: str) -> np.ndarray:
        q = self._vec(self._features(query, expand=True))
        return self.matrix @ q if self.matrix.size else np.zeros(0)
