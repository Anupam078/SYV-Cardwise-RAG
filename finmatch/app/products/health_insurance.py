"""Health insurance engine.

Premium model (documented, synthetic): an insurer's base premium (1 adult, age 30, metro,
Rs 5 lakh cover) is scaled by sum insured, eldest age, family size, city tier and
pre-existing-disease loading. The insurer's real quote comes after underwriting; the UI
labels every premium as an estimate.

Pipeline: hard filters (who is covered, entry age, serious PED acceptance) -> pick the
smallest sum-insured option that meets the need -> estimate premium -> budget check
(soft: over-budget plans are 'closest matches') -> 0-100 score -> top N.
"""

from __future__ import annotations

from typing import Any

from app.core.product import Document, Metric, ProductModule, Recommendation, lakh, rs
from app.core.questionnaire import Answer
from app.products.common import finalize, lin

AGE_FACTOR = [(30, 1.0), (41, 1.45), (51, 2.2), (61, 3.4), (70, 4.6)]
PED_LOADING = {"none": 1.0, "lifestyle": 1.10, "serious": 1.25}
ROOM_LABEL = {"no_limit": "no room-rent limit", "single_private": "single private room", "1pct_si": "room rent capped at 1% of sum insured per day"}
PRIORITY_LABEL = {
    "no_copay": "no co-payment", "no_room_limit": "no room-rent limit", "large_network": "large cashless network",
    "short_ped_wait": "short waiting period", "restore": "sum insured restore", "opd": "OPD cover",
    "high_claim_ratio": "high claim settlement ratio",
}
W = {"value": 25, "affordability": 10, "claims": 15, "network": 10, "waiting": 10, "priorities": 20, "extras": 10}


def age_factor(age: float) -> float:
    pts = AGE_FACTOR
    if age <= pts[0][0]:
        return pts[0][1]
    for (a0, f0), (a1, f1) in zip(pts, pts[1:]):
        if age <= a1:
            return f0 + (f1 - f0) * (age - a0) / (a1 - a0)
    return pts[-1][1]


class HealthInsuranceModule(ProductModule):
    product_type = "health_insurance"
    display_name = "Health Insurance"
    tagline = "Family floater, individual & senior citizen plans"
    icon = "🩺"
    engine_version = "1.0.0"
    keywords = ("health", "mediclaim", "hospital", "medical", "insurance for parents", "family floater",
                "co-pay", "copay", "room rent", "cashless", "maternity", "pre-existing", "sum insured", "opd")

    def estimate_premium(self, plan: dict[str, Any], a: dict[str, Answer], si: int) -> float:
        cov = self.option_meta("coverage_for", a["coverage_for"])
        age = self.option_meta("eldest_age", a["eldest_age"])["age"]
        city = self.option_meta("city_tier", a["city_tier"])["factor"]
        family = 1 + 0.6 * (cov["adults"] - 1) + 0.15 * cov["children"]
        p = plan["basePremium"] * (si / 500_000) ** 0.6 * age_factor(age) * family * city * PED_LOADING[a["pre_existing"]]
        return round(p / 10) * 10

    def _priority_fit(self, plan: dict[str, Any], prio: str) -> float:
        return {
            "no_copay": {0: 1.0, 10: 0.4}.get(plan["copayPct"], 0.0),
            "no_room_limit": {"no_limit": 1.0, "single_private": 0.6}.get(plan["roomRent"], 0.0),
            "large_network": lin(plan["networkHospitals"], 3000, 12000),
            "short_ped_wait": lin(4 - plan["pedWaitingYears"], 0, 3),
            "restore": 1.0 if plan["restoreBenefit"] else 0.0,
            "opd": 1.0 if plan["opdCover"] else 0.0,
            "high_claim_ratio": lin(plan["claimSettlementRatio"], 90, 99),
        }[prio]

    def recommend(self, a: dict[str, Answer], top_n: int = 3) -> Any:
        target = self.option_meta("sum_insured", a["sum_insured"])["target"]
        max_prem = self.option_meta("budget", a["budget"])["maxPremium"]
        age = self.option_meta("eldest_age", a["eldest_age"])["age"]
        excluded: dict[str, str] = {}
        rows = []
        for plan in self.catalog:
            if a["coverage_for"] not in plan["covers"]:
                excluded[plan["id"]] = "plan does not cover this family type"
                continue
            if not plan["minEntryAge"] <= age <= plan["maxEntryAge"]:
                excluded[plan["id"]] = "outside entry age"
                continue
            if a["pre_existing"] == "serious" and not plan["acceptsSeriousPed"]:
                excluded[plan["id"]] = "does not accept major pre-existing illness"
                continue
            options = sorted(plan["sumInsuredOptions"])
            si = next((s for s in options if s >= target), options[-1])
            premium = self.estimate_premium(plan, a, si)
            rows.append({"plan": plan, "si": si, "premium": premium,
                         "within": max_prem is None or premium <= max_prem})

        passing = [r for r in rows if r["within"]]
        best_value = max((r["si"] / r["premium"] for r in (passing or rows)), default=1)
        recs_pass = [self._build(r, a, best_value, target, max_prem, False) for r in passing]
        recs_relax = [self._build(r, a, best_value, target, max_prem, True) for r in rows if not r["within"]]
        return finalize(self.engine_version, recs_pass, recs_relax, top_n, excluded,
                        "No plan accepts this profile. Senior-citizen or disease-specific plans, "
                        "available directly from insurers, may be an option.")

    def _build(self, r, a, best_value, target, max_prem, relaxed) -> Recommendation:
        p, si, prem = r["plan"], r["si"], r["premium"]
        prios = list(a.get("priorities", []))
        parts = {
            "value": W["value"] * min(1.0, (si / prem) / best_value),
            "affordability": W["affordability"] * (1.0 if max_prem is None else lin(1.0 - prem / max_prem, 0.0, 0.4) * 0.8 + (0.2 if prem <= max_prem else 0)),
            "claims": W["claims"] * lin(p["claimSettlementRatio"], 85, 99),
            "network": W["network"] * lin(p["networkHospitals"], 3000, 12000),
            "waiting": W["waiting"] * (lin(4 - p["pedWaitingYears"], 0, 3) if a["pre_existing"] != "none" else 0.7 + 0.3 * lin(4 - p["pedWaitingYears"], 0, 3)),
            "priorities": W["priorities"] * (sum(self._priority_fit(p, x) for x in prios) / len(prios) if prios else 0.5),
        }
        if a.get("planning_family") == "yes":
            m = p["maternity"]
            parts["extras"] = W["extras"] * ((1.0 if m["waitingYears"] <= 2 else 0.6) if m["covered"] else 0.0)
        else:
            parts["extras"] = W["extras"] * (0.5 * (1 if p["restoreBenefit"] else 0) + 0.5 * lin(p["noClaimBonusPct"], 0, 50))
        score = round(sum(parts.values()), 1)

        reasons = [f"Covers {lakh(si)} for about {rs(prem)} a year" + (" - within your budget." if not relaxed and max_prem else ".")]
        if p["claimSettlementRatio"] >= 95:
            reasons.append(f"Strong claim settlement ratio of {p['claimSettlementRatio']:g}%.")
        sat = [PRIORITY_LABEL[x] for x in prios if self._priority_fit(p, x) >= 0.9]
        if sat:
            reasons.append("Matches what you asked for: " + ", ".join(sat) + ".")
        if a["pre_existing"] != "none" and p["pedWaitingYears"] <= 2:
            reasons.append(f"Pre-existing conditions covered after just {p['pedWaitingYears']} year(s).")
        if a.get("planning_family") == "yes" and p["maternity"]["covered"]:
            reasons.append(f"Maternity covered (up to {rs(p['maternity']['limit'])}) after {p['maternity']['waitingYears']} years.")
        caveats = []
        if si < target:
            caveats.append(f"Highest cover offered is {lakh(si)}, below the {lakh(target)} you wanted.")
        if a["pre_existing"] != "none":
            caveats.append(f"Pre-existing diseases are covered only after {p['pedWaitingYears']} year(s) of waiting.")
        if p["copayPct"]:
            caveats.append(f"{p['copayPct']}% co-payment: you pay that share of every claim.")
        if p["roomRent"] == "1pct_si":
            caveats.append("Room rent is capped; a costlier room reduces the whole claim proportionately.")
        if relaxed:
            caveats.append("Estimated premium is above your budget; shown as a closest match.")
        caveats.append("Premium is an estimate; the insurer quotes the final price after medical underwriting.")
        conf = "high" if a["pre_existing"] == "none" and not relaxed else "medium" if a["pre_existing"] != "serious" else "low"
        return Recommendation(
            product_id=p["id"], name=p["name"], provider=p["insurer"], score=score, score_parts=parts,
            metrics=[
                Metric("Cover (sum insured)", lakh(si), True),
                Metric("Est. premium / year", rs(prem), True),
                Metric("Claim settlement", f"{p['claimSettlementRatio']:g}%"),
                Metric("Cashless hospitals", f"{p['networkHospitals']:,}"),
                Metric("Co-pay / PED wait", f"{p['copayPct']}% / {p['pedWaitingYears']} yr"),
            ],
            reasons=reasons[:4], caveats=caveats, highlights=p.get("highlights", []), confidence=conf, relaxed=relaxed,
            facts={"sumInsuredRs": si, "estimatedPremiumRs": prem, "claimSettlementRatioPct": p["claimSettlementRatio"],
                   "networkHospitals": p["networkHospitals"], "copayPct": p["copayPct"], "pedWaitingYears": p["pedWaitingYears"],
                   "roomRent": p["roomRent"], "maternityCovered": p["maternity"]["covered"]},
        )

    def segment_key(self, a: dict[str, Answer]) -> str:
        return f"{a.get('coverage_for')}|{a.get('eldest_age')}"

    def to_documents(self, p: dict[str, Any]) -> list[Document]:
        n = p["name"]
        m = p["maternity"]
        sis = ", ".join(lakh(s) for s in sorted(p["sumInsuredOptions"]))
        covers = ", ".join(x.replace("_", " ") for x in p["covers"])
        docs = [
            ("overview", f"{n} is a {p['planKind'].replace('_', ' ')} health insurance plan from {p['insurer']}. It can cover: {covers}. Sum insured options: {sis}."),
            ("claims", f"{n} is offered by {p['insurer']}, which has a claim settlement ratio of {p['claimSettlementRatio']:g}% and {p['networkHospitals']:,} cashless network hospitals."),
            ("waiting", f"{n} waiting periods: {p['initialWaitingDays']} days initial waiting, pre-existing diseases covered after {p['pedWaitingYears']} years. "
             + ("Major pre-existing illnesses are accepted after underwriting." if p["acceptsSeriousPed"] else "Major pre-existing illnesses such as heart disease or cancer are generally not accepted.")),
            ("cost_sharing", f"{n} cost sharing: co-payment of {p['copayPct']}% per claim; {ROOM_LABEL[p['roomRent']]}." if p["copayPct"] else f"{n} cost sharing: no co-payment; {ROOM_LABEL[p['roomRent']]}."),
            ("benefits", f"{n} benefits: " + "; ".join(filter(None, [
                f"maternity cover up to {rs(m['limit'])} after {m['waitingYears']} years" if m["covered"] else "no maternity cover",
                f"OPD cover up to {rs(p['opdLimit'])} a year" if p["opdCover"] else "no OPD cover",
                "sum insured restore benefit" if p["restoreBenefit"] else "",
                f"{p['noClaimBonusPct']}% no-claim bonus per claim-free year",
            ])) + ". " + " ".join(p.get("features", []))),
            ("eligibility", f"{n} eligibility: entry age {p['minEntryAge']} to {p['maxEntryAge']} years."),
        ]
        return [Document(f"{p['id']}:{s}", self.product_type, p["id"], s, f"{n} - {s}", t) for s, t in docs]

    def summary(self, p: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": p["id"], "name": p["name"], "provider": p["insurer"], "planKind": p["planKind"],
            "sumInsured": f"{lakh(min(p['sumInsuredOptions']))} - {lakh(max(p['sumInsuredOptions']))}",
            "basePremium": p["basePremium"], "claimSettlementRatio": p["claimSettlementRatio"],
            "networkHospitals": p["networkHospitals"], "copayPct": p["copayPct"], "pedWaitingYears": p["pedWaitingYears"],
            "roomRent": ROOM_LABEL[p["roomRent"]], "maternity": p["maternity"]["covered"], "opd": p["opdCover"],
            "restore": p["restoreBenefit"], "entryAge": f"{p['minEntryAge']}-{p['maxEntryAge']}",
            "highlights": p.get("highlights", []), "applyUrl": p["applyUrl"],
        }

    def compare_fields(self) -> list[tuple[str, str]]:
        return [("provider", "Insurer"), ("planKind", "Plan type"), ("sumInsured", "Sum insured"),
                ("basePremium", "Base premium (Rs, 30y, 5L)"), ("claimSettlementRatio", "Claim settlement %"),
                ("networkHospitals", "Cashless hospitals"), ("copayPct", "Co-pay %"), ("pedWaitingYears", "PED wait (yrs)"),
                ("roomRent", "Room rent"), ("maternity", "Maternity"), ("opd", "OPD"), ("restore", "Restore"), ("entryAge", "Entry age")]
