"""The plug-in contract every financial product implements.

Adding a product (debit card, car insurance, home loan...) = one subclass of ProductModule
+ one questionnaire JSON + one catalog JSON. Nothing else in the platform changes:
chat, RAG indexing, collaborative signal, API, UI and admin all iterate over the registry.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.questionnaire import Answer, Questionnaire


@dataclass
class Metric:
    label: str
    value: str
    emphasis: bool = False


@dataclass
class Recommendation:
    product_id: str
    name: str
    provider: str
    score: float
    score_parts: dict[str, float]
    metrics: list[Metric]
    reasons: list[str]
    caveats: list[str]
    highlights: list[str]
    confidence: str = "medium"  # high | medium | low
    relaxed: bool = False  # passed eligibility but violates a soft preference (fee/budget)
    facts: dict[str, Any] = field(default_factory=dict)  # numbers the engine computed (for grounding)
    rank: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "productId": self.product_id,
            "name": self.name,
            "provider": self.provider,
            "score": round(self.score, 1),
            "scoreParts": {k: round(v, 1) for k, v in self.score_parts.items()},
            "metrics": [m.__dict__ for m in self.metrics],
            "reasons": self.reasons,
            "caveats": self.caveats,
            "highlights": self.highlights,
            "confidence": self.confidence,
            "relaxed": self.relaxed,
            "facts": self.facts,
        }


@dataclass
class EngineOutput:
    engine_version: str
    results: list[Recommendation]
    closest_matches: bool = False
    message: str = ""
    excluded: dict[str, str] = field(default_factory=dict)  # product_id -> reason (audit/debug)


@dataclass
class Document:
    """A RAG chunk: one concept, self-contained, starts with the product name."""

    id: str
    product_type: str
    product_id: str | None
    section: str
    title: str
    text: str


class ProductModule(ABC):
    product_type: str
    display_name: str
    tagline: str
    icon: str
    engine_version: str = "1.0.0"
    # words that suggest this product in free text ("mediclaim", "credit card"...)
    keywords: tuple[str, ...] = ()

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.questionnaire = Questionnaire.load(data_dir / "questionnaires" / f"{self.product_type}.json")
        self.catalog: list[dict[str, Any]] = self.load_catalog()
        self.by_id = {item["id"]: item for item in self.catalog}

    def load_catalog(self) -> list[dict[str, Any]]:
        path = self.data_dir / "generated" / f"{self.product_type}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [i for i in raw["items"] if i.get("active", True)]

    # ---- recommendation -------------------------------------------------------
    @abstractmethod
    def recommend(self, answers: dict[str, Answer], top_n: int = 3) -> EngineOutput:
        """Pure, deterministic: same answers + same catalog => same output."""

    @abstractmethod
    def segment_key(self, answers: dict[str, Answer]) -> str:
        """Coarse user segment used by the collaborative 'people like you' signal."""

    # ---- content for RAG + UI ---------------------------------------------------
    @abstractmethod
    def to_documents(self, item: dict[str, Any]) -> list[Document]:
        """Structured fields -> short factual chunks (numbers always match the catalog)."""

    @abstractmethod
    def summary(self, item: dict[str, Any]) -> dict[str, Any]:
        """Compact representation for catalog listing and comparison tables."""

    def compare_fields(self) -> list[tuple[str, str]]:
        """(key, label) pairs shown in the side-by-side comparison table."""
        return []

    def describe(self) -> dict[str, Any]:
        return {
            "productType": self.product_type,
            "name": self.display_name,
            "tagline": self.tagline,
            "icon": self.icon,
            "questions": len(self.questionnaire.questions),
            "catalogSize": len(self.catalog),
            "engineVersion": self.engine_version,
            "title": self.questionnaire.title,
            "intro": self.questionnaire.intro,
        }

    # helpers shared by products
    def option_meta(self, question_id: str, value: str) -> dict[str, Any]:
        return self.questionnaire.get(question_id).option(value).meta


def rs(amount: float) -> str:
    """Format rupees with Indian digit grouping: 1234567 -> 'Rs 12,34,567'."""
    n = int(round(amount))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{sign}Rs {s}"


def lakh(amount: float) -> str:
    """Cover amounts read better in lakh/crore in India: 5000000 -> 'Rs 50 lakh'."""
    if amount >= 10_000_000:
        v = amount / 10_000_000
        return f"Rs {v:g} crore"
    return f"Rs {amount / 100_000:g} lakh"


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))
