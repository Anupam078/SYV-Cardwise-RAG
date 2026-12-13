"""Parity with CardWise v1: the Python engine must reproduce the 10 golden personas
(computed by the original reference prototype on the original 12-card seed)."""

import json
from pathlib import Path

import pytest

from app.products.credit_card import CreditCardModule

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = json.loads((ROOT / "data" / "legacy" / "personas.golden.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def legacy_engine():
    m = CreditCardModule(ROOT / "data")
    m.catalog = [c for c in m.catalog if c.get("source") == "cardwise_v1_seed"]
    assert len(m.catalog) == 12
    return m


@pytest.mark.parametrize("persona", GOLDEN["personas"], ids=lambda p: p["persona"])
def test_golden_persona(legacy_engine, persona):
    out = legacy_engine.recommend(persona["answers"], top_n=3)
    strict = [r for r in out.results if not r.relaxed]
    assert [r.product_id for r in strict] == [e["cardId"] for e in persona["expectedTop3"]]
    for r, e in zip(strict, persona["expectedTop3"]):
        assert abs(r.score - e["score"]) <= GOLDEN["scoreTolerance"]
        assert abs(r.facts["netAnnualValueRs"] - e["netAnnualValueRs"]) <= 1
    relaxed_ids = {r.product_id for r in out.results if r.relaxed}
    assert relaxed_ids <= set(persona["feeRelaxedOnly"])


def test_deterministic(legacy_engine):
    a = GOLDEN["personas"][1]["answers"]
    assert [r.to_dict() for r in legacy_engine.recommend(a).results] == [r.to_dict() for r in legacy_engine.recommend(a).results]
