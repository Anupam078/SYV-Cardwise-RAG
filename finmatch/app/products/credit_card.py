"""Credit card engine.

A faithful Python port of the CardWise v1 engine (docs/04 in the original repo and
docs/reference/engine_prototype.py). tests/test_credit_card_golden.py proves parity with
the 10 golden personas (score within +/-1.0, identical ranking).

Pipeline: spend allocation -> reward per slice (with monthly caps) -> fees/waiver ->
hard filters (income, credit score, fee tolerance) -> 0-100 score -> top N.
"""

from __future__ import annotations

from typing import Any

from app.core.product import Document, EngineOutput, Metric, ProductModule, Recommendation, rs
from app.core.questionnaire import Answer

# ---- documented heuristics (one place, so the team can tune them) -----------------
ONLINE_SHARE = 0.35
CATEGORY_SHARE_ONLINE = 0.45
CATEGORY_SHARE_OFFLINE = 0.70
UPI_SHARE = {"yes": 0.15, "maybe": 0.10, "no": 0.0}
FEE_FIT_DEFAULT_MAX = 5000
LOW_APR = 14.0
W_VALUE, W_FEE, W_REWARD, W_ELIG = 45, 15, 15, 10

CATEGORY_LABEL = {
    "dining": "dining", "fuel": "fuel", "travel": "travel", "groceries": "groceries",
    "bills_utilities": "bills & utilities", "entertainment": "entertainment",
}
PLATFORM_LABEL = {"amazon": "Amazon", "flipkart": "Flipkart", "myntra": "Myntra", "other": "other online sites"}


def slice_reward(spend: float, rate: float, cap: float | None, base: float) -> float:
    """Monthly reward on one slice; spend beyond the cap earns the base rate."""
    if cap is None:
        return spend * rate / 100
    cap_spend = cap * 100 / rate
    if spend <= cap_spend:
        return spend * rate / 100
    return cap + (spend - cap_spend) * base / 100


class CreditCardModule(ProductModule):
    product_type = "credit_card"
    display_name = "Credit Cards"
    tagline = "Cashback, rewards, travel & lifetime-free cards"
    icon = "💳"
    engine_version = "1.0.0"
    keywords = ("credit card", "card", "cashback", "rupay", "lounge", "reward points", "annual fee", "joining fee")

    # ------------------------------------------------------------------ engine
    def _evaluate(self, a: dict[str, Answer], card: dict[str, Any]) -> dict[str, Any] | None:
        spend_opt = self.option_meta("monthly_spend", a["monthly_spend"])
        S = spend_opt["midpoint"]
        online = a["online_shopper"] == "yes"
        onl = ONLINE_SHARE if online else 0.0
        cat = CATEGORY_SHARE_ONLINE if online else CATEGORY_SHARE_OFFLINE
        upi = UPI_SHARE[a["upi_on_card"]]
        plats = list(a.get("platforms", [])) if online else []
        cats = list(a["categories"])

        r = card["rewards"]
        base = r["baseRatePct"]
        breakdown: list[tuple[str, float]] = []
        capped = False
        pr = {p["platform"]: p for p in r["platformRates"]}
        for p in plats:
            sl = S * onl / len(plats)
            e = pr.get(p)
            if e:
                m = slice_reward(sl, e["ratePct"], e["monthlyCapRs"], base)
                capped |= e["monthlyCapRs"] is not None and sl > e["monthlyCapRs"] * 100 / e["ratePct"]
            else:
                m = sl * base / 100
            breakdown.append((PLATFORM_LABEL.get(p, p), m))
        cr = {x["category"]: x for x in r["categoryRates"]}
        for k in cats:
            sl = S * cat / len(cats)
            e = cr.get(k)
            if e:
                m = slice_reward(sl, e["ratePct"], e["monthlyCapRs"], base)
                capped |= e["monthlyCapRs"] is not None and sl > e["monthlyCapRs"] * 100 / e["ratePct"]
            else:
                m = sl * base / 100
            breakdown.append((CATEGORY_LABEL.get(k, k), m))
        if r["upiRatePct"] is not None:
            breakdown.append(("UPI payments", S * upi * r["upiRatePct"] / 100))
        used = (onl if plats else 0) + cat + upi
        breakdown.append(("everything else", S * (1 - used) * base / 100))

        monthly = sum(m for _, m in breakdown)
        benefit = monthly * 12
        annual_spend = S * 12
        f = card["fees"]
        waived = bool(f["annualWaiverSpend"]) and annual_spend >= f["annualWaiverSpend"]
        eff_fee = 0 if waived else f["annual"]
        net = benefit - eff_fee

        # ---- hard filters: eligibility
        e = card["eligibility"]
        inc = self.option_meta("income", a["income"])
        if inc["max"] is not None and inc["max"] < e["minMonthlyIncome"]:
            return {"excluded": "income below issuer minimum"}
        im = 10 if inc["min"] >= 1.5 * e["minMonthlyIncome"] else 7 if inc["min"] >= e["minMonthlyIncome"] else 3
        sc = self.option_meta("credit_score", a["credit_score"])
        if sc["min"] is None:
            sm: int | None = 3
        else:
            if sc["max"] < e["minCreditScore"]:
                return {"excluded": "credit score below issuer minimum"}
            sm = 10 if sc["min"] >= e["minCreditScore"] + 50 else 7 if sc["min"] >= e["minCreditScore"] else 3
        if a["credit_score"] == "new_to_credit":
            sm = 10 if e["minCreditScore"] == 0 else None
        if sm is None:
            return {"excluded": "card needs an existing credit history"}

        max_fee = self.option_meta("fee_tolerance", a["fee_tolerance"])["maxFee"]
        fee_ok = max_fee is None or (f["joining"] <= max_fee and eff_fee <= max_fee)
        return {
            "card": card, "net": net, "benefit": benefit, "eff_fee": eff_fee, "waived": waived,
            "elig": min(im, sm), "im": im, "sm": sm, "fee_ok": fee_ok, "capped": capped,
            "breakdown": breakdown, "annual_spend": annual_spend,
        }

    def _score(self, x: dict[str, Any], a: dict[str, Answer], max_net: float) -> dict[str, float]:
        c = x["card"]
        f = c["fees"]
        v = W_VALUE * max(0.0, min(1.0, x["net"] / max_net)) if max_net > 0 else 0.0
        max_fee = self.option_meta("fee_tolerance", a["fee_tolerance"])["maxFee"] or FEE_FIT_DEFAULT_MAX
        fee = max(f["joining"], x["eff_fee"])
        ff = W_FEE * max(0.0, 1 - fee / max_fee)
        p, t = a["reward_pref"], c["rewards"]["type"]
        lounge = c["features"]["loungeVisitsPerYear"]
        if p == "no_pref":
            pf = 10
        elif p == "cashback":
            pf = 15 if t == "cashback" else 5 if t == "points" else 3
        elif p == "points":
            pf = 15 if t == "points" else 8 if t == "travel" else 5
        else:
            pf = 15 if t == "travel" else 8 if lounge > 0 else 0
        u, ue = a["upi_on_card"], c["features"]["upiEnabled"]
        uf = (7 if ue else 0) if u == "yes" else (5 if ue else 3) if u == "maybe" else 4
        em, e = c["features"]["emiConversion"], a["emi"]
        low = em["available"] and em["interestAprPct"] <= LOW_APR
        if e == "often":
            ef = 8 if low else 4 if em["available"] else 0
        elif e == "sometimes":
            ef = 5 if low else 3 if em["available"] else 1
        else:
            ef = 4
        return {"value": v, "feeFit": ff, "rewardFit": pf, "featureFit": uf + ef, "eligibility": x["elig"]}

    def _build(self, x: dict[str, Any], parts: dict[str, float], a: dict[str, Answer], relaxed: bool) -> Recommendation:
        c = x["card"]
        f = c["fees"]
        reasons: list[str] = []
        top = sorted([b for b in x["breakdown"] if b[0] != "everything else"], key=lambda b: -b[1])[:2]
        for label, m in top:
            if m * 12 >= 300:
                reasons.append(f"Earns about {rs(m * 12)}/year on {label}.")
        if f["annual"] == 0:
            reasons.append("Lifetime free: no annual fee to recover.")
        elif x["waived"]:
            reasons.append(f"Annual fee waived at your spend level (waiver above {rs(f['annualWaiverSpend'])}/year).")
        if a["upi_on_card"] != "no" and c["features"]["upiEnabled"]:
            reasons.append(f"{c['network']} card you can link to UPI apps.")
        em = c["features"]["emiConversion"]
        if a["emi"] != "never" and em["available"] and em["interestAprPct"] <= LOW_APR:
            reasons.append(f"Low-cost EMI conversion at {em['interestAprPct']:g}% a year.")
        if a["reward_pref"] == "travel" and c["features"]["loungeVisitsPerYear"]:
            reasons.append(f"{c['features']['loungeVisitsPerYear']} complimentary lounge visits a year.")
        reasons = reasons[:4] or ["Good overall fit for your answers."]

        caveats = []
        if x["capped"]:
            caveats.append("Monthly reward caps apply - spend above the cap earns the base rate.")
        if a["credit_score"] == "dont_know":
            caveats.append("You didn't know your credit score, so eligibility is less certain.")
        if relaxed:
            caveats.append("Fee is above the limit you chose; shown as a closest match.")
        caveats.append("Approval and credit limit are decided by the issuer.")
        conf = "high" if x["im"] >= 7 and x["sm"] >= 7 and a["credit_score"] != "dont_know" else (
            "low" if a["credit_score"] == "dont_know" or min(x["im"], x["sm"]) == 3 else "medium")

        metrics = [
            Metric("Est. yearly benefit", rs(x["benefit"]), True),
            Metric("Joining / annual fee", f"{rs(f['joining'])} / {rs(f['annual'])}"),
            Metric("Fee you'd pay", rs(x["eff_fee"])),
            Metric("Net yearly value", rs(x["net"]), True),
        ]
        return Recommendation(
            product_id=c["id"], name=c["name"], provider=c["issuer"],
            score=round(sum(parts.values()), 1), score_parts=parts, metrics=metrics,
            reasons=reasons, caveats=caveats, highlights=c.get("cashbackHighlights", []),
            confidence=conf, relaxed=relaxed,
            facts={
                "estimatedAnnualBenefitRs": round(x["benefit"]), "effectiveAnnualFeeRs": x["eff_fee"],
                "netAnnualValueRs": round(x["net"]), "joiningFeeRs": f["joining"], "annualFeeRs": f["annual"],
                "annualWaiverSpendRs": f["annualWaiverSpend"], "network": c["network"],
                "breakdownPerYearRs": {k: round(m * 12) for k, m in x["breakdown"]},
            },
        )

    def recommend(self, answers: dict[str, Answer], top_n: int = 3) -> EngineOutput:
        evaluated, excluded = [], {}
        for card in self.catalog:
            x = self._evaluate(answers, card)
            if "excluded" in x:
                excluded[card["id"]] = x["excluded"]
            else:
                evaluated.append(x)
        passing = [x for x in evaluated if x["fee_ok"]]
        relaxed = [x for x in evaluated if not x["fee_ok"]]
        max_net = max((x["net"] for x in passing), default=0)
        recs = [self._build(x, self._score(x, answers, max_net), answers, False) for x in passing]
        recs.sort(key=lambda r: (-r.score, -r.facts["netAnnualValueRs"], r.product_id))
        recs = recs[:top_n]
        closest = False
        if len(recs) < top_n and relaxed:
            ref = max_net or max((x["net"] for x in relaxed), default=0)
            extra = [self._build(x, self._score(x, answers, ref), answers, True) for x in relaxed]
            extra.sort(key=lambda r: (-r.score, -r.facts["netAnnualValueRs"], r.product_id))
            recs += extra[: top_n - len(recs)]
            closest = True
        for i, r in enumerate(recs, 1):
            r.rank = i
        msg = "" if recs else (
            "No card matches your eligibility yet. Building a credit history (for example with a "
            "secured card against a fixed deposit) or a higher income band would open more options."
        )
        return EngineOutput(self.engine_version, recs, closest, msg, excluded)

    def segment_key(self, answers: dict[str, Answer]) -> str:
        return f"{answers.get('income')}|{answers.get('reward_pref')}"

    # ------------------------------------------------------------------ content
    def to_documents(self, c: dict[str, Any]) -> list[Document]:
        n, f, r, ft = c["name"], c["fees"], c["rewards"], c["features"]
        docs = [
            ("overview", f"{n} is a {c['tier'].replace('_', ' ')} {r['type']} credit card from {c['issuer']} on the {c['network']} network."),
            ("fees", f"{n} fees: joining fee {rs(f['joining'])} and annual fee {rs(f['annual'])}."
             + (f" The annual fee is waived if you spend {rs(f['annualWaiverSpend'])} or more in a year." if f["annualWaiverSpend"] else "")
             + (" It is lifetime free." if f["joining"] == 0 and f["annual"] == 0 else "")),
            ("eligibility", f"{n} eligibility: minimum monthly income {rs(c['eligibility']['minMonthlyIncome'])}"
             + (f" and a credit score of at least {c['eligibility']['minCreditScore']}." if c["eligibility"]["minCreditScore"] else "; no credit history is required.")),
        ]
        rw = [f"{r['baseRatePct']:g}% on all other spends"]
        for x in r["categoryRates"]:
            cap = f" (capped at {rs(x['monthlyCapRs'])} per month)" if x["monthlyCapRs"] else ""
            rw.append(f"{x['ratePct']:g}% on {CATEGORY_LABEL.get(x['category'], x['category'])}{cap}")
        for x in r["platformRates"]:
            cap = f" (capped at {rs(x['monthlyCapRs'])} per month)" if x["monthlyCapRs"] else ""
            rw.append(f"{x['ratePct']:g}% on {PLATFORM_LABEL.get(x['platform'], x['platform'])}{cap}")
        if r["upiRatePct"] is not None:
            rw.append(f"{r['upiRatePct']:g}% on UPI payments")
        docs.append(("rewards", f"{n} rewards: " + "; ".join(rw) + "."))
        docs.append(("benefits", f"{n} benefits: " + " ".join(c.get("benefits", []))))
        em = ft["emiConversion"]
        docs.append(("emi", f"{n} EMI conversion: " + (
            f"available with {em['processingFeePct']:g}% processing fee and {em['interestAprPct']:g}% annual interest." if em["available"] else "not available.")))
        extra = []
        if ft["loungeVisitsPerYear"]:
            extra.append(f"{ft['loungeVisitsPerYear']} complimentary airport lounge visits per year")
        if ft["fuelSurchargeWaiver"]:
            extra.append("1% fuel surcharge waiver")
        extra.append("can be linked to UPI" if ft["upiEnabled"] else "cannot be used on UPI")
        docs.append(("features", f"{n} features: " + ", ".join(extra) + "."))
        return [Document(f"{c['id']}:{s}", self.product_type, c["id"], s, f"{n} - {s}", t) for s, t in docs]

    def summary(self, c: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": c["id"], "name": c["name"], "provider": c["issuer"], "network": c["network"],
            "tier": c["tier"], "rewardType": c["rewards"]["type"],
            "joiningFee": c["fees"]["joining"], "annualFee": c["fees"]["annual"],
            "feeWaiverSpend": c["fees"]["annualWaiverSpend"],
            "baseRate": f"{c['rewards']['baseRatePct']:g}%",
            "minIncome": c["eligibility"]["minMonthlyIncome"], "minScore": c["eligibility"]["minCreditScore"],
            "upi": c["features"]["upiEnabled"], "lounge": c["features"]["loungeVisitsPerYear"],
            "emiApr": c["features"]["emiConversion"]["interestAprPct"] if c["features"]["emiConversion"]["available"] else None,
            "highlights": c.get("cashbackHighlights", []), "applyUrl": c["applyUrl"],
        }

    def compare_fields(self) -> list[tuple[str, str]]:
        return [("provider", "Issuer"), ("network", "Network"), ("rewardType", "Reward type"),
                ("joiningFee", "Joining fee (Rs)"), ("annualFee", "Annual fee (Rs)"),
                ("feeWaiverSpend", "Fee waiver spend (Rs)"), ("baseRate", "Base reward"),
                ("minIncome", "Min monthly income (Rs)"), ("minScore", "Min credit score"),
                ("upi", "UPI enabled"), ("lounge", "Lounge visits/yr"), ("emiApr", "EMI APR %")]
