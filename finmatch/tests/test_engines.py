"""Engine invariants for every product + the synthetic population (property-style tests)."""

import json
import random
from pathlib import Path

import pytest

from app.products.personal_loan import emi
from app.products.term_life import cover_needed

ROOT = Path(__file__).resolve().parent.parent


def users(pt, n=150):
    lines = (ROOT / "data" / "generated" / f"users_{pt}.jsonl").read_text().splitlines()
    return [json.loads(x)["answers"] for x in random.Random(1).sample(lines, n)]


@pytest.mark.parametrize("pt", ["credit_card", "health_insurance", "term_life", "personal_loan"])
def test_invariants_on_synthetic_population(container, pt):
    m = container.registry.get(pt)
    for a in users(pt):
        out = m.recommend(a, top_n=3)
        assert len(out.results) <= 3
        assert [r.rank for r in out.results] == list(range(1, len(out.results) + 1))
        strict = [r for r in out.results if not r.relaxed]
        assert [r.score for r in strict] == sorted([r.score for r in strict], reverse=True)
        for r in out.results:
            assert 0 <= r.score <= 100.5, r
            assert r.product_id not in out.excluded  # excluded products never recommended
            assert r.reasons and r.caveats and r.metrics
        if not out.results:
            assert out.message  # empty result always explains why
        assert m.recommend(a).results[0].to_dict() == out.results[0].to_dict() if out.results else True  # deterministic


def test_health_age_filter(container):
    m = container.registry.get("health_insurance")
    a = dict(coverage_for="parents", eldest_age="66_plus", city_tier="metro", pre_existing="lifestyle",
             sum_insured="5_10l", budget="above_60k", priorities=["no_copay"])
    out = m.recommend(a)
    assert out.results
    for r in out.results:
        assert m.by_id[r.product_id]["maxEntryAge"] >= 70


def test_health_serious_ped_excludes(container):
    m = container.registry.get("health_insurance")
    a = dict(coverage_for="self", eldest_age="36_45", city_tier="metro", pre_existing="serious",
             sum_insured="5_10l", budget="above_60k", priorities=["opd"])
    for r in m.recommend(a, top_n=10).results:
        assert m.by_id[r.product_id]["acceptsSeriousPed"]


def test_term_cover_needed():
    assert cover_needed(30, 1_000_000, 2, 0, 0) == 20_000_000
    assert cover_needed(30, 1_000_000, 0, 0, 0) == 10_000_000  # no dependents halves it
    assert cover_needed(50, 400_000, 2, 0, 50_000_000) == 2_500_000  # minimum Rs 25 lakh


def test_smoker_pays_more(container):
    m = container.registry.get("term_life")
    base = dict(age="30_39", annual_income="10l_20l", dependents="1_2", loans="none", existing_cover="none",
                cover_till="60", riders=["none"], budget="above_40k", priority="lowest_premium")
    ns = {r.product_id: r.facts["estimatedPremiumRs"] for r in m.recommend({**base, "smoker": "no"}, 10).results}
    sm = {r.product_id: r.facts["estimatedPremiumRs"] for r in m.recommend({**base, "smoker": "yes"}, 10).results}
    common = set(ns) & set(sm)
    assert common and all(sm[p] > ns[p] for p in common)


def test_emi_formula():
    assert round(emi(100000, 12, 12)) == 8885  # standard textbook value
    assert emi(120000, 0, 12) == 10000


def test_loan_foir_filter(container):
    m = container.registry.get("personal_loan")
    a = dict(amount="10l_25l", tenure="12", monthly_income="under_25k", employment="salaried",
             credit_score="750_plus", existing_emi="above_25k", priority="lowest_cost")
    out = m.recommend(a)
    assert out.results == [] and "income" in out.message.lower()


def test_better_score_gets_lower_rate(container):
    m = container.registry.get("personal_loan")
    a = dict(amount="1l_3l", tenure="36", monthly_income="50k_100k", employment="salaried", existing_emi="none", priority="lowest_cost")
    good = {r.product_id: r.facts["ratePct"] for r in m.recommend({**a, "credit_score": "750_plus"}, 10).results}
    ok = {r.product_id: r.facts["ratePct"] for r in m.recommend({**a, "credit_score": "700_749"}, 10).results}
    common = set(good) & set(ok)
    assert common and all(good[p] < ok[p] for p in common)


def test_collaborative_bounded(container):
    m = container.registry.get("credit_card")
    a = users("credit_card", 1)[0]
    out = container.recommender.recommend(m, a)
    for r in out.results:
        assert 0 <= r.score_parts.get("community", 0) <= container.settings.COLLAB_WEIGHT


def test_collaborative_recovers_hidden_appeal(container):
    """The model never sees the hidden appeal, only click logs - it should still rank like it."""
    ap = json.loads((ROOT / "data" / "generated" / "hidden_appeal_credit_card.json").read_text())
    lift = container.collab.global_lift["credit_card"]
    ids = list(lift)

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for pos, i in enumerate(order):
            r[i] = pos
        return r

    ra, rl = ranks([ap[i] for i in ids]), ranks([lift[i] for i in ids])
    n = len(ids)
    rho = 1 - 6 * sum((x - y) ** 2 for x, y in zip(ra, rl)) / (n * (n * n - 1))
    assert rho > 0.5
