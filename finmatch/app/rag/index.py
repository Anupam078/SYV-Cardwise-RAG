"""Corpus building + hybrid search.

Corpus = (a) product chunks generated from *structured catalog fields* by each ProductModule
(so every number in a chunk equals the catalog), plus (b) knowledge-base articles split on
'## ' headings (one concept per chunk).

Search = Reciprocal Rank Fusion (RRF) of up to three rankers:
    BM25 (exact words)  +  TF-IDF cosine (vector space)  +  dense embeddings (optional, Ollama)
    rrf(d) = sum over rankers of 1 / (60 + rank_r(d))
RRF needs no score calibration between rankers, which is why it is the standard way to fuse.
Relevance gate: a hit is kept only if its TF-IDF cosine (absolute 0..1) >= RAG_MIN_SCORE, or its
dense cosine >= 0.55, so 'no good answer' is detected instead of returning random chunks.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.config import Settings
from app.core.product import Document
from app.rag.lexical import BM25, TfidfIndex
from app.rag.text import slug

log = logging.getLogger("finmatch.rag")
RRF_K = 60


@dataclass
class Hit:
    doc: Document
    score: float  # fused RRF score (ranking)
    relevance: float  # absolute relevance used for gating (0..1)
    signals: dict[str, float]

    def to_dict(self) -> dict:
        d = self.doc
        return {"id": d.id, "productType": d.product_type, "productId": d.product_id, "section": d.section,
                "title": d.title, "text": d.text, "score": round(self.score, 4), "relevance": round(self.relevance, 3),
                "signals": {k: round(v, 3) for k, v in self.signals.items()}}


def _kb_doc(topic: str, title: str | None, lines: list[str]) -> Document | None:
    body = " ".join(x.strip() for x in lines if x.strip() and not x.startswith(">")).strip()
    if not (title and body):
        return None
    return Document(f"kb:{topic}:{slug(title)}", topic, None, "glossary", title, f"{title}: {body}")


def load_kb(kb_dir: Path) -> list[Document]:
    """One chunk per '## ' heading; topic (file name) doubles as the product type filter."""
    docs = []
    for path in sorted(kb_dir.glob("*.md")):
        title, buf = None, []
        for line in path.read_text(encoding="utf-8").splitlines() + ["## "]:
            if line.startswith("## "):
                if d := _kb_doc(path.stem, title, buf):
                    docs.append(d)
                title, buf = line[3:].strip(), []
            elif not line.startswith("# "):
                buf.append(line)
    return docs


class HybridIndex:
    def __init__(self, docs: list[Document], settings: Settings) -> None:
        self.s = settings
        self.docs = docs
        texts = [d.text for d in docs]
        self.bm25 = BM25(texts)
        self.tfidf = TfidfIndex(texts)
        self.dense: np.ndarray | None = None
        self.mode = "hybrid-lexical (bm25 + tfidf)"
        if settings.EMBEDDINGS.lower() == "ollama":
            self._build_dense(texts)

    # ---------------------------------------------------------------- dense (optional)
    def _build_dense(self, texts: list[str]) -> None:
        from app.llm.providers import ollama_embed

        cache_path = self.s.DB_PATH.parent / f"embeddings_{slug(self.s.EMBED_MODEL)}.json"
        cache: dict[str, list[float]] = {}
        if cache_path.exists():
            cache = json.loads(cache_path.read_text())
        keys = [hashlib.sha256(t.encode()).hexdigest()[:16] for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in cache]
        try:
            for start in range(0, len(missing), 32):
                batch = missing[start:start + 32]
                vecs = ollama_embed(self.s, ["search_document: " + texts[i] for i in batch])
                for i, v in zip(batch, vecs):
                    cache[keys[i]] = v
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache))
            m = np.array([cache[k] for k in keys], dtype=float)
            self.dense = m / np.linalg.norm(m, axis=1, keepdims=True)
            self.mode = "hybrid (bm25 + tfidf + dense)"
            log.info("dense index ready: %d vectors (%d newly embedded)", len(keys), len(missing))
        except Exception as exc:  # Ollama down -> lexical only, never fail startup
            log.warning("dense embeddings unavailable (%s); using lexical retrieval only", exc)

    def _dense_scores(self, query: str) -> np.ndarray | None:
        if self.dense is None:
            return None
        from app.llm.providers import ollama_embed

        try:
            q = np.array(ollama_embed(self.s, ["search_query: " + query])[0], dtype=float)
            return self.dense @ (q / np.linalg.norm(q))
        except Exception:
            return None

    # ---------------------------------------------------------------- search
    def search(self, query: str, *, k: int | None = None, product_types: set[str] | None = None,
               product_ids: set[str] | None = None, kb_boost: float = 0.0, gate: bool = True) -> list[Hit]:
        k = k or self.s.RAG_TOP_K
        mask = np.array([
            (product_ids is None or d.product_id in product_ids)
            and (product_types is None or d.product_type in product_types or (d.product_type == "general" and product_ids is None))
            for d in self.docs
        ])
        if not mask.any():
            return []
        rankers = {"bm25": self.bm25.scores(query), "tfidf": self.tfidf.scores(query)}
        dense = self._dense_scores(query)
        if dense is not None:
            rankers["dense"] = dense
        fused = np.zeros(len(self.docs))
        for sc in rankers.values():
            sc = np.where(mask, sc, -np.inf)
            order = np.argsort(-sc)
            ranks = np.empty(len(sc), dtype=int)
            ranks[order] = np.arange(1, len(sc) + 1)
            fused += np.where((sc > 0) & mask, 1.0 / (RRF_K + ranks), 0.0)
        if kb_boost:
            fused += np.array([kb_boost if d.product_id is None else 0.0 for d in self.docs]) * (fused > 0)
        order = np.argsort(-fused)
        hits = []
        for i in order:
            if fused[i] <= 0 or not mask[i]:
                break
            rel = float(rankers["tfidf"][i])
            if dense is not None:
                rel = max(rel, float((dense[i] - 0.45) / 0.4))
            sig = {n: float(v[i]) for n, v in rankers.items()}
            if gate and rel < self.s.RAG_MIN_SCORE:
                continue
            hits.append(Hit(self.docs[i], float(fused[i]), min(1.0, rel), sig))
            if len(hits) >= k:
                break
        return hits

    def stats(self) -> dict:
        by: dict[str, int] = {}
        for d in self.docs:
            key = f"{d.product_type}:{'kb' if d.product_id is None else 'catalog'}"
            by[key] = by.get(key, 0) + 1
        return {"chunks": len(self.docs), "mode": self.mode, "vocabulary": len(self.tfidf.vocab), "byType": by}
