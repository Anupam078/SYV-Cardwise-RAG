"""Term life insurance engine.

Step 1 - how much cover is needed (income-multiple / needs heuristic, documented):
    multiple = 20 (<35 yrs) | 15 (<45) | 10 (<55) | 6 ; halved if nobody depends on you
    need = income x multiple + outstanding loans - existing cover, min Rs 25 lakh,
    rounded up to the next Rs 25 lakh, capped by each insurer's max income multiple.
Step 2 - premium per plan = base rate per lakh x cover x age curve x smoker loading
    x term factor x (1 + rider costs).
Step 3 - hard filters (entry age, min income, max maturity age), budget as soft filter,
    0-100 score (price, claim settlement, solvency, riders, user priority, eligibility).
"""

from __future__ import annotations

import math
from typing import Any

from app.core.product import Document, Metric, ProductModule, Recommendation, lakh, rs
from app.core.questionnaire import Answer
from app.products.common import finalize, lin

TERM_FACTOR = {"60": 1.0, "70": 1.25, "85": 1.6}
RIDER_LABEL = {"critical_illness": "critical illness", "accidental_death": "accidental death",
               "waiver_of_premium": "waiver of premium", "terminal_illness": "terminal illness"}
PAYOUT_LABEL = {"lump_sum": "lump sum", "monthly_income": "monthly income", "lump_sum_plus_monthly": "lump sum plus monthly income"}
W = {"price": 30, "claims": 25, "solvency": 5, "riders": 15, "priority": 15, "eligibility": 10}


def cover_needed(age: float, income: float, dependents: int, loans: float, existing: float) -> int:
    multiple = 20 if age < 35 else 15 if age < 45 else 10 if age < 55 else 6
    if dependents == 0:
        multiple /= 2
    need = max(2_500_000, income * multiple + loans - existing)
    return int(math.ceil(need / 2_500_000) * 2_500_000)


class TermLifeModule(ProductModule):
    product_type = "term_life"
    display_name = "Term Life Insurance"
    tagline = "Pure protection cover for your family"
    icon = "🛡️"
    engine_version = "1.0.0"
    keywords = ("term", "life insurance", "life cover", "term plan", "death", "nominee", "rider",
                "critical illness", "solvency", "claim settlement")

    def recommend(self, a: dict[str, Answer], top_n: int = 3) -> Any:
        age = self.option_meta("age", a["age"])["age"]
        income = self.option_meta("annual_income", a["annual_income"])["income"]
        income_min = self.option_meta("annual_income", a["annual_income"])["min"]
        dependents = self.option_meta("dependents", a["dependents"])["count"]
        loans = self.option_meta("loans", a["loans"])["amount"]
        existing = self.option_meta("existing_cover", a["existing_cover"])["amount"]
        till = int(a["cover_till"])
        max_prem = self.option_meta("budget", a["budget"])["maxPremium"]
        need = cover_needed(age, income, dependents, loans, existing)
        wanted = [r for r in a.get("riders", []) if r != "none"]

        excluded: dict[str, str] = {}
        rows = []
        if till - age < 5:
            return finalize(self.engine_version, [], [], top_n, {},
                            "The cover-till age you chose is too close to your current age; choose a later age.")
        for p in self.catalog:
            if age > p["maxEntryAge"]:
                excluded[p["id"]] = "above max entry age"
                continue
            if income_min < p["minAnnualIncome"] and (self.option_meta("annual_income", a["annual_income"])["max"] or 1e12) < p["minAnnualIncome"]:
                excluded[p["id"]] = "income below insurer minimum"
                continue
            if p["maxMaturityAge"] < till:
                excluded[p["id"]] = "cannot cover till the chosen age"
                continue
            cover = min(need, int(income * p["maxCoverMultiple"] // 2_500_000 * 2_500_000) or 2_500_000)
            prem = (p["baseRatePerLakh"] * cover / 100_000 * 1.065 ** (age - 30)
                    * (p["smokerLoading"] if a["smoker"] == "yes" else 1.0) * TERM_FACTOR[a["cover_till"]])
            offered = [r for r in wanted if r in p["riders"]]
            prem *= 1 + sum(p["riderCostPct"] for _ in offered) / 100
            prem = round(prem / 10) * 10
            rows.append({"p": p, "cover": cover, "premium": prem, "offered": offered,
                         "within": max_prem is None or prem <= max_prem})
        passing = [r for r in rows if r["within"]]
        pool = passing or rows
        best_rate = min((r["premium"] / r["cover"] for r in pool), default=1)
        build = lambda r, rel: self._build(r, a, best_rate, need, wanted, max_prem, income, age, rel)  # noqa: E731
        return finalize(self.engine_version, [build(r, False) for r in passing],
                        [build(r, True) for r in rows if not r["within"]], top_n, excluded,
                        "No plan fits this age and income combination.")

    def _build(self, r, a, best_rate, need, wanted, max_prem, income, age, relaxed) -> Recommendation:
        p, cover, prem = r["p"], r["cover"], r["premium"]
        price = best_rate / (prem / cover)
        csr = lin(p["claimSettlementRatio"], 95, 99.5)
        flex = min(1.0, len(p["payoutOptions"]) / 3 + (0.2 if p["returnOfPremium"] else 0))
        prio = {"lowest_premium": price, "claim_settlement": csr, "flexibility": flex}[a["priority"]]
        inc_margin = 1.0 if income >= 2 * p["minAnnualIncome"] else 0.7
        age_margin = 1.0 if age + 10 <= p["maxEntryAge"] else 0.6
        parts = {
            "price": W["price"] * price,
            "claims": W["claims"] * csr,
            "solvency": W["solvency"] * lin(p["solvencyRatio"], 1.5, 2.5),
            "riders": W["riders"] * (len(r["offered"]) / len(wanted) if wanted else 1.0),
            "priority": W["priority"] * prio,
            "eligibility": W["eligibility"] * min(inc_margin, age_margin),
        }
        reasons = [f"{lakh(cover)} cover till age {a['cover_till']} for about {rs(prem)} a year."]
        if p["claimSettlementRatio"] >= 98:
            reasons.append(f"Excellent claim settlement ratio of {p['claimSettlementRatio']:g}%.")
        if r["offered"]:
            reasons.append("Offers the riders you wanted: " + ", ".join(RIDER_LABEL[x] for x in r["offered"]) + ".")
        if a["priority"] == "flexibility" and len(p["payoutOptions"]) > 1:
            reasons.append("Flexible payout: " + ", ".join(PAYOUT_LABEL[x] for x in p["payoutOptions"]) + ".")
        if price >= 0.95:
            reasons.append("Among the lowest premiums for this cover.")
        caveats = []
        if cover < need:
            caveats.append(f"Insurer caps cover at {p['maxCoverMultiple']}x income, so cover is {lakh(cover)} vs the {lakh(need)} we estimate you need.")
        missing = [RIDER_LABEL[x] for x in wanted if x not in r["offered"]]
        if missing:
            caveats.append("Does not offer: " + ", ".join(missing) + ".")
        if a["smoker"] == "yes":
            caveats.append("Smoker rates applied; always disclose tobacco use or claims can be rejected.")
        if relaxed:
            caveats.append("Estimated premium is above your budget; shown as a closest match.")
        caveats.append("Premium is indicative; final price depends on medical tests and underwriting.")
        return Recommendation(
            product_id=p["id"], name=p["name"], provider=p["insurer"], score=round(sum(parts.values()), 1),
            score_parts=parts,
            metrics=[Metric("Life cover", lakh(cover), True), Metric("Est. premium / year", rs(prem), True),
                     Metric("Claim settlement", f"{p['claimSettlementRatio']:g}%"),
                     Metric("Solvency ratio", f"{p['solvencyRatio']:g}"),
                     Metric("Cover till", f"age {a['cover_till']}")],
            reasons=reasons[:4], caveats=caveats, highlights=p.get("highlights", []),
            confidence="high" if not relaxed and cover >= need else "medium", relaxed=relaxed,
            facts={"coverRs": cover, "coverNeededRs": need, "estimatedPremiumRs": prem,
                   "claimSettlementRatioPct": p["claimSettlementRatio"], "solvencyRatio": p["solvencyRatio"],
                   "coverTillAge": int(a["cover_till"])},
        )

    def segment_key(self, a: dict[str, Answer]) -> str:
        return f"{a.get('age')}|{a.get('annual_income')}"

    def to_documents(self, p: dict[str, Any]) -> list[Document]:
        n = p["name"]
        docs = [
            ("overview", f"{n} is a term life insurance plan from {p['insurer']}. Base premium is about {rs(p['baseRatePerLakh'])} per lakh of cover per year for a 30-year-old non-smoker covered till 60."),
            ("claims", f"{n} is from {p['insurer']}, with a claim settlement ratio of {p['claimSettlementRatio']:g}% and a solvency ratio of {p['solvencyRatio']:g}."),
            ("eligibility", f"{n} eligibility: entry age up to {p['maxEntryAge']} years, cover up to age {p['maxMaturityAge']}, minimum annual income {rs(p['minAnnualIncome'])}, cover up to {p['maxCoverMultiple']} times annual income."),
            ("riders", f"{n} riders: " + (", ".join(RIDER_LABEL[x] for x in p["riders"]) if p["riders"] else "none") + f". Each rider adds about {p['riderCostPct']}% to the premium."),
            ("payout", f"{n} payout options: " + ", ".join(PAYOUT_LABEL[x] for x in p["payoutOptions"]) + "." + (" A return-of-premium variant is available." if p["returnOfPremium"] else "") + f" Smokers pay about {p['smokerLoading']:g} times the non-smoker premium. " + " ".join(p.get("features", []))),
        ]
        return [Document(f"{p['id']}:{s}", self.product_type, p["id"], s, f"{n} - {s}", t) for s, t in docs]

    def summary(self, p: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": p["id"], "name": p["name"], "provider": p["insurer"], "baseRatePerLakh": p["baseRatePerLakh"],
            "claimSettlementRatio": p["claimSettlementRatio"], "solvencyRatio": p["solvencyRatio"],
            "maxEntryAge": p["maxEntryAge"], "maxMaturityAge": p["maxMaturityAge"], "minAnnualIncome": p["minAnnualIncome"],
            "maxCoverMultiple": p["maxCoverMultiple"], "riders": ", ".join(RIDER_LABEL[x] for x in p["riders"]) or "none",
            "payouts": ", ".join(PAYOUT_LABEL[x] for x in p["payoutOptions"]), "returnOfPremium": p["returnOfPremium"],
            "highlights": p.get("highlights", []), "applyUrl": p["applyUrl"],
        }

    def compare_fields(self) -> list[tuple[str, str]]:
        return [("provider", "Insurer"), ("baseRatePerLakh", "Rate per lakh (Rs)"), ("claimSettlementRatio", "Claim settlement %"),
                ("solvencyRatio", "Solvency ratio"), ("maxEntryAge", "Max entry age"), ("maxMaturityAge", "Cover up to age"),
                ("minAnnualIncome", "Min income (Rs/yr)"), ("maxCoverMultiple", "Max cover (x income)"),
                ("riders", "Riders"), ("payouts", "Payout options"), ("returnOfPremium", "Return of premium")]
