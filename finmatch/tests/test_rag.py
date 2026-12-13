"""Retrieval quality, routing, grounding and LLM fallback behaviour."""

import json
from pathlib import Path

from app.llm.providers import LLMError, LLMProvider
from app.rag import grounding
from app.rag.qa import QAService

ROOT = Path(__file__).resolve().parent.parent


def test_retrieval_quality_floor(container):
    """Regression guard on the synthetic eval set (measured: hit@1 0.93, hit@3 1.0)."""
    ev = json.loads((ROOT / "data" / "generated" / "rag_eval.json").read_text())
    hit3 = 0
    for row in ev:
        ents = container.qa.entities(row["question"])
        pt = row["productType"] or (ents[0][0] if ents else None) or container.qa.detect_product_type(row["question"])
        ids = [h.doc.id for h in container.qa._retrieve(row["question"], ents, pt)][:3]
        hit3 += row["expected"] in ids
    assert hit3 / len(ev) >= 0.9


def test_definition_answer(container):
    a = container.qa.ask("What is a co-payment in health insurance?")
    assert a.route == "qa" and a.mode == "extractive" and "co-pay" in a.text.lower()
    assert a.sources[0]["id"].startswith("kb:health_insurance")


def test_product_fact_answer_matches_catalog(container):
    a = container.qa.ask("What is the annual fee of Nova Marketplace Plus?")
    assert "Rs 499" in a.text and a.sources[0]["productId"] == "nova-marketplace-plus"


def test_compare_route(container):
    a = container.qa.ask("Compare Nova Marketplace Plus vs Lotus Grocery Bills")
    assert a.route == "compare" and a.table and len(a.table["products"]) == 2


def test_recommend_route_never_ranks_with_llm(container):
    a = container.qa.ask("Which credit card is best for me?")
    assert a.route == "recommend" and a.product_type == "credit_card" and not a.sources


def test_off_topic_returns_no_answer(container):
    a = container.qa.ask("Who won the cricket world cup in 1983?")
    assert a.route == "no_answer"


def test_grounding_rules():
    src = "Nova Marketplace Plus fees: joining fee Rs 499 and annual fee Rs 499, waived above Rs 50,000. Sum insured Rs 10 lakh."
    assert grounding.check("The annual fee is Rs 499, waived above Rs 50,000.", src)[0]
    assert grounding.check("Cover is Rs 10 lakh.", src)[0]  # unit-aware: 10 lakh == 1000000
    assert grounding.check("Cover is Rs 1,000,000.", src)[0]
    assert not grounding.check("The annual fee is Rs 999.", src)[0]
    assert not grounding.check("It gives 7% cashback.", src)[0]


def test_grounding_catches_swapped_numbers():
    """The CardWise learn/03 failure: a model swapped lounge visits (2 <-> 16) between cards."""
    facts = {"Zenith Travel Elite": "Zenith Travel Elite: 16 lounge visits per year",
             "Everyday Plus": "Everyday Plus: 2 lounge visits per year, annual fee Rs 1,500"}
    src = " ".join(facts.values())
    bad = "Zenith Travel Elite gives 1,500 lounge visits. Everyday Plus gives 16 lounge visits."
    assert not grounding.check(bad, src, facts)[0]


class FakeLLM(LLMProvider):
    name = "fake"

    def __init__(self, settings, reply=None, fail=False):
        super().__init__(settings)
        self.reply, self.fail = reply, fail

    def _generate(self, system, user, max_tokens, temperature):
        if self.fail:
            raise TimeoutError("simulated timeout")
        return self.reply


def test_llm_answer_used_when_grounded(container):
    qa = QAService(container.registry, container.index, FakeLLM(container.settings, "Its annual fee is Rs 499."))
    a = qa.ask("What is the annual fee of Nova Marketplace Plus?")
    assert a.mode == "llm" and a.grounding == "verified"


def test_llm_hallucination_rejected(container):
    qa = QAService(container.registry, container.index, FakeLLM(container.settings, "Its annual fee is Rs 299."))
    a = qa.ask("What is the annual fee of Nova Marketplace Plus?")
    assert a.mode == "extractive" and "rejected" in a.grounding and "Rs 499" in a.text


def test_llm_down_falls_back_and_breaker_opens(container):
    llm = FakeLLM(container.settings, fail=True)
    qa = QAService(container.registry, container.index, llm)
    for _ in range(4):
        a = qa.ask("What is a restore benefit?")
        assert a.mode == "extractive"
    assert not llm.breaker.allow()  # circuit open: no more slow calls
    try:
        llm.generate("s", "u")
        raise AssertionError("should not call while open")
    except LLMError:
        pass
