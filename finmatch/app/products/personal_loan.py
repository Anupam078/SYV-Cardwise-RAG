"""Personal loan engine.

Risk-based pricing (documented, synthetic): each lender publishes a rate range; the rate a
user is likely to get = rate_min + (rate_max - rate_min) x risk, where risk comes from the
credit-score band (750+ -> 0.1 ... below 650 -> 1.0).
EMI = P r (1+r)^n / ((1+r)^n - 1). Total cost = total interest + processing fee.
FOIR (fixed obligations to income ratio) = (existing EMIs + new EMI) / income; lenders
rarely go above 60%, so that is a hard filter.
"""

from __future__ import annotations

from typing import Any

from app.core.product import Document, Metric, ProductModule, Recommendation, rs
from app.core.questionnaire import Answer
from app.products.common import finalize, lin

MAX_FOIR = 0.60
W = {"cost": 35, "fees": 10, "speed": 10, "prepayment": 10, "priority": 15, "eligibility": 20}


def emi(principal: float, annual_rate_pct: float, months: int) -> float:
    r = annual_rate_pct / 1200
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


class PersonalLoanModule(ProductModule):
    product_type = "personal_loan"
    display_name = "Personal Loans"
    tagline = "Instant personal loans from banks, NBFCs & fintechs"
    icon = "💰"
    engine_version = "1.0.0"
    keywords = ("loan", "personal loan", "borrow", "interest rate", "emi", "foreclosure", "prepayment",
                "processing fee", "disbursal", "foir", "tenure")

    def _speed(self, hours: int) -> float:
        return 1.0 if hours <= 24 else 0.7 if hours <= 48 else 0.5 if hours <= 72 else 0.3

    def _prepay(self, p: dict[str, Any]) -> float:
        return max(0.0, 1 - p["prepaymentChargePct"] / 5 - p["lockInMonths"] / 24)

    def recommend(self, a: dict[str, Answer], top_n: int = 3) -> Any:
        amount = self.option_meta("amount", a["amount"])["amount"]
        months = self.option_meta("tenure", a["tenure"])["months"]
        inc = self.option_meta("monthly_income", a["monthly_income"])
        income = inc["income"]
        sc = self.option_meta("credit_score", a["credit_score"])
        existing = self.option_meta("existing_emi", a["existing_emi"])["amount"]
        excluded: dict[str, str] = {}
        rows = []
        for p in self.catalog:
            if a["employment"] not in p["employmentTypes"]:
                excluded[p["id"]] = "employment type not served"
                continue
            if inc["max"] is not None and inc["max"] < p["minMonthlyIncome"]:
                excluded[p["id"]] = "income below lender minimum"
                continue
            if sc.get("max") is not None and sc["max"] < p["minCreditScore"]:
                excluded[p["id"]] = "credit score below lender minimum"
                continue
            if not p["minAmount"] <= amount <= p["maxAmount"]:
                excluded[p["id"]] = "loan amount outside lender range"
                continue
            n = min(max(months, p["minTenureMonths"]), p["maxTenureMonths"])
            rate = round(p["rateMin"] + (p["rateMax"] - p["rateMin"]) * sc["risk"], 2)
            e = emi(amount, rate, n)
            foir = (existing + e) / income
            if foir > MAX_FOIR:
                excluded[p["id"]] = "EMI would take total obligations above 60% of income"
                continue
            fee = amount * p["processingFeePct"] / 100
            if p.get("processingFeeCap"):
                fee = min(fee, p["processingFeeCap"])
            interest = e * n - amount
            rows.append({"p": p, "rate": rate, "emi": e, "months": n, "foir": foir, "fee": fee,
                         "interest": interest, "cost": interest + fee})
        best = min((r["cost"] for r in rows), default=1)
        recs = [self._build(r, a, best, months, sc) for r in rows]
        msg = ("No lender fits right now. Most common reasons: the EMI would be too high for your income "
               "(try a longer tenure or smaller amount) or the credit score is below lender minimums.")
        return finalize(self.engine_version, recs, [], top_n, excluded, msg)

    def _build(self, r, a, best, months, sc) -> Recommendation:
        p = r["p"]
        cost_ratio = best / r["cost"] if r["cost"] else 1.0
        fee_fit = lin(4 - p["processingFeePct"], 0, 4)
        speed, prepay = self._speed(p["disbursalHours"]), self._prepay(p)
        prio = {"lowest_cost": cost_ratio, "fast_disbursal": speed, "low_fees": fee_fit, "flexible_prepayment": prepay}[a["priority"]]
        score_margin = 0.5 if sc.get("min") is None else lin(sc["min"] - p["minCreditScore"], 0, 75)
        parts = {
            "cost": W["cost"] * cost_ratio,
            "fees": W["fees"] * fee_fit,
            "speed": W["speed"] * speed,
            "prepayment": W["prepayment"] * prepay,
            "priority": W["priority"] * prio,
            "eligibility": W["eligibility"] * (0.5 * score_margin + 0.5 * lin(MAX_FOIR - r["foir"], 0, 0.3)),
        }
        reasons = [f"Likely rate {r['rate']:g}% a year: EMI about {rs(r['emi'])} for {r['months']} months."]
        if cost_ratio >= 0.97:
            reasons.append(f"Lowest total cost of borrowing among eligible lenders ({rs(r['cost'])}).")
        if p["disbursalHours"] <= 24:
            reasons.append(f"Money typically disbursed within {p['disbursalHours']} hours.")
        if p["prepaymentChargePct"] == 0:
            reasons.append("No prepayment or foreclosure charges.")
        if p["processingFeePct"] <= 1:
            reasons.append(f"Low processing fee of {p['processingFeePct']:g}%.")
        caveats = []
        if r["months"] != months:
            caveats.append(f"Lender allows {p['minTenureMonths']}-{p['maxTenureMonths']} months, so we used {r['months']} months.")
        if r["foir"] > 0.5:
            caveats.append(f"Your EMIs would use {r['foir'] * 100:.0f}% of income - approval may be harder.")
        if a["credit_score"] == "dont_know":
            caveats.append("Rate assumes an average credit score; check your score for an accurate quote.")
        if p["lockInMonths"]:
            caveats.append(f"Cannot prepay for the first {p['lockInMonths']} months.")
        caveats.append("Final rate and approval are decided by the lender after verification.")
        return Recommendation(
            product_id=p["id"], name=p["name"], provider=p["lender"], score=round(sum(parts.values()), 1), score_parts=parts,
            metrics=[Metric("Likely interest rate", f"{r['rate']:g}% p.a.", True), Metric("Monthly EMI", rs(r["emi"]), True),
                     Metric("Processing fee", rs(r["fee"])), Metric("Total interest", rs(r["interest"])),
                     Metric("Total cost", rs(r["cost"]))],
            reasons=reasons[:4], caveats=caveats, highlights=p.get("highlights", []),
            confidence="high" if r["foir"] <= 0.5 and a["credit_score"] in {"750_plus", "700_749"} else "medium",
            facts={"ratePct": r["rate"], "emiRs": round(r["emi"]), "tenureMonths": r["months"], "processingFeeRs": round(r["fee"]),
                   "totalInterestRs": round(r["interest"]), "totalCostRs": round(r["cost"]), "foirPct": round(r["foir"] * 100)},
        )

    def segment_key(self, a: dict[str, Answer]) -> str:
        return f"{a.get('credit_score')}|{a.get('employment')}"

    def to_documents(self, p: dict[str, Any]) -> list[Document]:
        n = p["name"]
        cap = f" (capped at {rs(p['processingFeeCap'])})" if p.get("processingFeeCap") else ""
        docs = [
            ("overview", f"{n} is a personal loan from {p['lender']}, a {p['lenderType']}. Loan amounts from {rs(p['minAmount'])} to {rs(p['maxAmount'])} over {p['minTenureMonths']} to {p['maxTenureMonths']} months."),
            ("rates", f"{n} interest rate ranges from {p['rateMin']:g}% to {p['rateMax']:g}% per year depending on credit profile. Processing fee is {p['processingFeePct']:g}% of the loan amount{cap}."),
            ("eligibility", f"{n} eligibility: minimum monthly income {rs(p['minMonthlyIncome'])}, minimum credit score {p['minCreditScore']}, open to " + " and ".join(x.replace("_", "-") for x in p["employmentTypes"]) + " applicants."),
            ("prepayment", f"{n} prepayment: " + (f"{p['prepaymentChargePct']:g}% charge on the outstanding amount" if p["prepaymentChargePct"] else "no prepayment or foreclosure charges") + (f", allowed after a lock-in of {p['lockInMonths']} months." if p["lockInMonths"] else ", allowed any time.")),
            ("process", f"{n} disbursal: typically within {p['disbursalHours']} hours of approval. " + " ".join(p.get("features", []))),
        ]
        return [Document(f"{p['id']}:{s}", self.product_type, p["id"], s, f"{n} - {s}", t) for s, t in docs]

    def summary(self, p: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": p["id"], "name": p["name"], "provider": p["lender"], "lenderType": p["lenderType"],
            "rate": f"{p['rateMin']:g}% - {p['rateMax']:g}%", "processingFeePct": p["processingFeePct"],
            "amount": f"{rs(p['minAmount'])} - {rs(p['maxAmount'])}", "tenure": f"{p['minTenureMonths']}-{p['maxTenureMonths']} m",
            "minMonthlyIncome": p["minMonthlyIncome"], "minCreditScore": p["minCreditScore"],
            "disbursalHours": p["disbursalHours"], "prepaymentChargePct": p["prepaymentChargePct"],
            "employment": ", ".join(p["employmentTypes"]), "highlights": p.get("highlights", []), "applyUrl": p["applyUrl"],
        }

    def compare_fields(self) -> list[tuple[str, str]]:
        return [("provider", "Lender"), ("lenderType", "Lender type"), ("rate", "Interest rate"),
                ("processingFeePct", "Processing fee %"), ("amount", "Loan amount"), ("tenure", "Tenure"),
                ("minMonthlyIncome", "Min income (Rs/m)"), ("minCreditScore", "Min credit score"),
                ("disbursalHours", "Disbursal (hrs)"), ("prepaymentChargePct", "Prepayment charge %"), ("employment", "Employment")]
