"""Builds every long-lived component once at startup (simple dependency injection)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from app.config import Settings, get_settings
from app.core.product import Document
from app.llm.providers import LLMProvider, make_provider
from app.products import Registry
from app.rag.index import HybridIndex, load_kb
from app.rag.qa import QAService
from app.recsys.collaborative import CollaborativeSignal
from app.recsys.recommender import HybridRecommender
from app.storage.db import Database

log = logging.getLogger("finmatch")


@dataclass
class Container:
    settings: Settings
    registry: Registry
    index: HybridIndex
    llm: LLMProvider
    qa: QAService
    collab: CollaborativeSignal
    recommender: HybridRecommender
    db: Database
    startup_ms: int


def build(settings: Settings | None = None) -> Container:
    t0 = time.perf_counter()
    s = settings or get_settings()
    registry = Registry(s.DATA_DIR)
    docs: list[Document] = [d for m in registry for item in m.catalog for d in m.to_documents(item)]
    docs += load_kb(s.DATA_DIR / "knowledge_base")
    index = HybridIndex(docs, s)
    llm = make_provider(s)
    collab = CollaborativeSignal(s.DATA_DIR, list(registry.modules))
    recommender = HybridRecommender(collab, s.COLLAB_WEIGHT, s.TOP_N)
    db = Database(s.DB_PATH)
    ms = int((time.perf_counter() - t0) * 1000)
    log.info("startup: %d products, %d chunks, llm=%s, %d ms", sum(len(m.catalog) for m in registry), len(docs), llm.name, ms)
    return Container(s, registry, index, llm, QAService(registry, index, llm), collab, recommender, db, ms)
