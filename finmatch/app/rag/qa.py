"""Question answering: route -> retrieve -> answer (LLM if available, verified) -> fallback.

Routing (deterministic, before any retrieval):
  compare    "compare A vs B", "A or B"           -> side-by-side table straight from the catalog
  recommend  "which card is best for me?"        -> hand off to the guided questionnaire
             (ranking is the engine's job, never the LLM's - avoids confident wrong advice)
  qa         everything else                     -> RAG answer with sources
Answer generation:
  1. retrieve top chunks (filtered to the products named in the question, if any)
  2. if an LLM is configured: generate from the chunks only, then run the grounding check
  3. else / on failure / on ungrounded numbers: extractive answer = the best chunk(s) verbatim
     (grounded by construction, so the platform is safe with no LLM at all)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.llm.providers import LLMError, LLMProvider
from app.products import Registry
from app.rag import grounding
from app.rag.index import Hit, HybridIndex

COMPARE = re.compile(r"\b(compare|comparison|vs\.?|versus|difference between|better)\b", re.I)
RECOMMEND = re.compile(r"\b(which|best|recommend|suggest|should i (get|take|buy|choose)|right for me|good for me|top)\b", re.I)
DEFINITION = re.compile(r"^(what('s| is| are| does)|meaning|define|explain|how (does|do|is|much))\b", re.I)
NAME_FILLER = {"and", "the", "of", "card", "plan", "loan", "insurance"}
NO_ANSWER = ("I couldn't find reliable information about that in our knowledge base. "
             "Try rephrasing, ask about a specific product, or check the provider's website.")

SYSTEM_PROMPT = """You are FinMatch, a careful assistant for Indian retail financial products.
Answer ONLY from the CONTEXT. If the context does not contain the answer, say you don't have that information.
Rules: at most 90 words; plain English; copy numbers exactly as written in the context; never invent numbers,
never promise approval, returns or claim payment; do not mention the word "context"."""


@dataclass
class Answer:
    route: str  # qa | compare | recommend | no_answer
    text: str
    mode: str  # llm | extractive | comparison | route | none
    sources: list[dict] = field(default_factory=list)
    product_type: str | None = None
    table: dict | None = None
    grounding: str = ""

    def to_dict(self) -> dict:
        return {"route": self.route, "answer": self.text, "mode": self.mode, "sources": self.sources,
                "productType": self.product_type, "table": self.table, "grounding": self.grounding}


class QAService:
    def __init__(self, registry: Registry, index: HybridIndex, llm: LLMProvider) -> None:
        self.registry, self.index, self.llm = registry, index, llm
        names = []
        for m in registry:
            for it in m.catalog:
                names.append((it["name"].lower(), m.product_type, it["id"], it["name"]))
        self.names = sorted(names, key=lambda x: -len(x[0]))

    # ------------------------------------------------------------------ understanding
    def entities(self, q: str) -> list[tuple[str, str, str]]:
        """Product names mentioned in the question (longest match first, no overlaps)."""
        ql = q.lower()
        found, taken = [], []
        for name, pt, pid, display in self.names:
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", ql):
                if not any(s < m.end() and m.start() < e for s, e in taken):
                    taken.append((m.start(), m.end()))
                    found.append((pt, pid, display))
        # Fuzzy fallback: users rarely type exact names ("Lotus Grocery Bills" for "Lotus Grocery and Bills").
        # Accept a name when all its distinctive words appear in the question.
        qtok = set(re.findall(r"[a-z0-9]+", ql))
        got = {f[1] for f in found}
        for name, pt, pid, display in self.names:
            words = set(re.findall(r"[a-z0-9]+", name)) - NAME_FILLER
            if pid not in got and len(words) >= 2 and words <= qtok:
                found.append((pt, pid, display))
                got.add(pid)
        return found

    def detect_product_type(self, q: str) -> str | None:
        ql = q.lower()
        best, best_score = None, 0
        for m in self.registry:
            score = sum(len(k) for k in m.keywords if re.search(rf"\b{re.escape(k)}\b", ql))
            if score > best_score:
                best, best_score = m.product_type, score
        return best

    # ------------------------------------------------------------------ answering
    def ask(self, question: str, product_type: str | None = None) -> Answer:
        q = question.strip()[:500]
        ents = self.entities(q)
        pt = product_type or (ents[0][0] if ents else None) or self.detect_product_type(q)

        if len(ents) >= 2 and (COMPARE.search(q) or " or " in q.lower()):
            return self.compare([e[1] for e in ents], q)
        if not ents and RECOMMEND.search(q) and not DEFINITION.search(q):
            m = self.registry.modules.get(pt) if pt else None
            text = (f"Picking the best {m.display_name.lower()} depends on your profile, so I'll ask a few quick questions "
                    "and rank the options with our engine." if m else
                    "Happy to help you choose. Which product are you looking for: a credit card, health insurance, "
                    "term life insurance or a personal loan?")
            return Answer("recommend", text, "route", product_type=pt)

        hits = self._retrieve(q, ents, pt)
        if not hits:
            return Answer("no_answer", NO_ANSWER, "none", product_type=pt)
        sources = [h.to_dict() for h in hits]
        if self.llm.enabled:
            try:
                text = self._generate(q, hits)
                per_entity = self._entity_facts(hits)
                ok, why = grounding.check(text, " ".join(h.doc.text for h in hits), per_entity)
                if ok:
                    return Answer("qa", text, "llm", sources, pt, grounding="verified")
                fallback = self._extractive(q, hits)
                return Answer("qa", fallback, "extractive", sources, pt, grounding=f"llm rejected - {why}")
            except LLMError as exc:
                return Answer("qa", self._extractive(q, hits), "extractive", sources, pt, grounding=f"llm unavailable - {exc}")
        return Answer("qa", self._extractive(q, hits), "extractive", sources, pt, grounding="extractive (verbatim sources)")

    def _retrieve(self, q: str, ents, pt: str | None) -> list[Hit]:
        is_def = bool(DEFINITION.search(q)) and not ents
        if ents:
            # Every chunk of the named product contains its name, so the name carries no signal
            # for *which* section answers the question: remove it before scoring.
            focus = q
            for _, _, display in ents:
                focus = re.sub(re.escape(display), " ", focus, flags=re.I)
            hits = self.index.search(focus, product_ids={e[1] for e in ents}, k=4, gate=False)
            return [h for h in hits if h.score >= hits[0].score * 0.6] if hits else []
        types = {pt} if pt else None
        hits = self.index.search(q, product_types=types, kb_boost=0.03 if is_def else 0.0)
        if not hits and types:
            hits = self.index.search(q, kb_boost=0.03 if is_def else 0.0)
        return hits

    @staticmethod
    def _extractive(q: str, hits: list[Hit]) -> str:
        top = hits[0]
        parts = [top.doc.text]
        for h in hits[1:3]:
            same_product = top.doc.product_id and h.doc.product_id == top.doc.product_id
            if (same_product and h.score >= top.score * 0.85) or (h.relevance >= 0.35 and h.score >= top.score * 0.9):
                parts.append(h.doc.text)
        return " ".join(parts)

    def _generate(self, q: str, hits: list[Hit]) -> str:
        ctx = "\n".join(f"- {h.doc.text}" for h in hits)
        return self.llm.generate(SYSTEM_PROMPT, f"CONTEXT:\n{ctx}\n\nQUESTION: {q}")

    def _entity_facts(self, hits: list[Hit]) -> dict[str, str]:
        out: dict[str, str] = {}
        for h in hits:
            if h.doc.product_id:
                _, item = self.registry.find_item(h.doc.product_id)
                if item:
                    out[item["name"]] = out.get(item["name"], "") + " " + h.doc.text
        return out

    # ------------------------------------------------------------------ comparison
    def compare(self, product_ids: list[str], question: str = "") -> Answer:
        pids = list(dict.fromkeys(product_ids))[:4]
        module, _ = self.registry.find_item(pids[0])
        items = [module.by_id[p] for p in pids if p in module.by_id]
        if len(items) < 2:
            return Answer("no_answer", "Please name at least two products of the same type to compare.", "none")
        summaries = [module.summary(i) for i in items]
        rows = [{"label": label, "values": [s.get(key) for s in summaries]} for key, label in module.compare_fields()]
        table = {"products": [s["name"] for s in summaries], "ids": pids, "rows": rows}
        text = f"Here is a side-by-side comparison of {', '.join(s['name'] for s in summaries)} from our catalog."
        return Answer("compare", text, "comparison", product_type=module.product_type, table=table,
                      grounding="structured catalog data")
