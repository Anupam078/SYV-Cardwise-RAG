# 04 — Questionnaire & Recommendation Engine Spec

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

**Where this runs:** the Node API (`apps/api/src/modules/questionnaire` and `.../recommendation`), as pure TypeScript — deliberately *not* in the Python AI service, so the product works when the AI service is down (`02` D14). The Python prototype in `docs/reference/` is only the numerical oracle for tests.

Machine-readable inputs: `data/questionnaire.json`, `data/cards.seed.json`.
Reference implementation (Python): `docs/reference/engine_prototype.py`. Golden expectations: `data/personas.golden.json`.
**The TypeScript engine must match the reference within ±1.0 score and the same ranking.**

## 1. Questionnaire (maps to the discussion doc, F4)
| # | id | Asks | Type | Discussion-doc item |
|---|---|---|---|---|
| 1 | income | Monthly income band | single | Limit / eligibility |
| 2 | credit_score | Score band (or new/unknown) | single | Limit / eligibility |
| 3 | monthly_spend | Avg monthly card spend band | single | Average spend per month |
| 4 | online_shopper | Shops online regularly? | boolean | Online shopper |
| 5 | platforms | Amazon / Flipkart / Myntra / Other | multi, **askIf** #4 = yes | Platforms |
| 6 | categories | Up to 3 of dining, fuel, travel, groceries, bills_utilities, entertainment | multi (max 3) | Spend categories |
| 7 | fee_tolerance | free_only / ≤₹500 / ≤₹1,500 / any | single | Joining fee up to 500, free cards |
| 8 | upi_on_card | yes / maybe / no | single | UPI spends on credit card (RuPay) |
| 9 | emi | often / sometimes / never | single | Convert spends to EMI |
| 10 | reward_pref | cashback / points / travel / no_pref | single | Cashback benefits |

9 questions if not an online shopper, 10 otherwise.

### State machine rules (pure module `questionnaire/`)
- State = `{ answers: Record<id, string|string[]>, currentQuestionId, status }`.
- `next(state)` returns the first question, in file order, that is unanswered and whose `askIf` holds. None left → `complete`.
- `submit(state, questionId, value)` validates: question exists and equals the current question (or is a *change* of a prior answer → re-derive; answers to questions whose `askIf` no longer holds are dropped); value ∈ option values; `multi` obeys `maxSelect` and non-empty; returns new state or a typed validation error.
- `back(state)` removes the most recent answer and returns to that question.
- Deterministic, no I/O, 100% unit-tested.

## 2. Recommendation engine (pure module `recommendation/`)
`recommend(profile, cards, opts) → { engineVersion, closestMatches, results[] }`. `ENGINE_VERSION = "1.0.0"`.

### 2.1 Spend allocation heuristic (documented assumption — constants in one file)
Let `S` = midpoint of the monthly spend band, `annual = 12·S`.
| Slice | Share of S |
|---|---|
| Online platforms | 0.35 if online_shopper=yes else 0; split equally across chosen platforms |
| Top categories | 0.45 if online_shopper=yes else 0.70; split equally across chosen categories |
| UPI | yes → 0.15, maybe → 0.10, no → 0 |
| Everything else | remainder, earns base rate |
(If online_shopper=yes but no platform chosen, the online share is treated as "other".)
Results are **estimates**; the UI says so.

### 2.2 Monthly reward for a slice
```
reward(slice, rate, cap, base):
  if cap is null: slice * rate/100
  capSpend = cap * 100 / rate
  if slice <= capSpend: slice * rate/100
  else: cap + (slice - capSpend) * base/100        # overflow earns base rate
```
- Platform slice `p`: card's `platformRates[p]` if present → `reward(...)`; otherwise base rate. (`other` entry applies only when user chose `other`.)
- Category slice `c`: card's `categoryRates[c]` if present → `reward(...)`; otherwise base.
- UPI slice: `slice * upiRatePct/100` if the card has `upiRatePct`; **0 if the card is not UPI-capable** (that spend can't go on the card).
- Remainder: `base`.
- `estimatedAnnualBenefit = 12 × Σ monthly rewards`.

### 2.3 Fees
`effectiveAnnualFee = 0` if `annualWaiverSpend` exists and `annual ≥ annualWaiverSpend`, else `fees.annual`.
`netAnnualValue = estimatedAnnualBenefit − effectiveAnnualFee`.
(Joining fee is shown separately and enters the fee-tolerance filter; it is not subtracted from steady-state value.)

### 2.4 Hard filters (excluded entirely)
1. **Income:** band.max is not null and `band.max < card.minMonthlyIncome`.
2. **Credit score:** score band known and `band.max < card.minCreditScore`; `new_to_credit` only passes cards with `minCreditScore == 0`. `dont_know` passes but is flagged (margin 3, confidence ↓).
3. **Fee tolerance:** if `maxFee != null` require `joining ≤ maxFee` **and** `effectiveAnnualFee ≤ maxFee`. Cards failing *only* this test are kept aside as "fee-relaxed" candidates (see 2.7).

### 2.5 Score (0–100, one decimal)
| Component | Max | Rule |
|---|---|---|
| Value | 45 | `45 × clamp(netAnnualValue / maxNetAmongPassing, 0, 1)`; 0 if max ≤ 0 |
| Fee fit | 15 | `15 × max(0, 1 − max(joining, effectiveAnnual) / F)`, where `F = maxFee` from the fee_tolerance option, or **5000 when maxFee is 0 or null** |
| Reward-type fit | 15 | table below |
| Feature fit | 15 | UPI (≤7) + EMI (≤8), table below |
| Eligibility margin | 10 | `min(incomeMargin, scoreMargin)`, table below |

**Reward-type fit** (`reward_pref` × card `rewards.type`):
| reward_pref | cashback card | points card | travel card |
|---|---|---|---|
| cashback | 15 | 5 | 3 |
| points | 5 | 15 | 8 |
| travel | 8 if `loungeVisitsPerYear>0` else 0 | 8 if lounge>0 else 0 | 15 |
| no_pref | 10 | 10 | 10 |

**Feature fit**
- UPI: `yes` → 7 if `upiEnabled` else 0 · `maybe` → 5 if enabled else 3 · `no` → 4.
- EMI: `often` → 8 if available and APR ≤ 14%, 4 if available, else 0 · `sometimes` → 5 / 3 / 1 (low-APR / available / none) · `never` → 4.

**Eligibility margin**
- income: `band.min ≥ 1.5 × minIncome` → 10 · `band.min ≥ minIncome` → 7 · straddles → 3.
- score: `band.min ≥ minScore + 50` → 10 · `band.min ≥ minScore` → 7 · straddles → 3 · unknown → 3 · `new_to_credit` with `minScore == 0` → 10.

### 2.6 Ordering, output, explanation data
Sort by score desc, then `netAnnualValue` desc, then `id` asc. Return top 3 (fewer is valid).
Each result includes: `rank, score, estimatedAnnualBenefitRs, effectiveAnnualFee, estimatedNetAnnualValueRs, breakdown[] (per slice ₹/year), scoreParts{}, reasons[], caveats[], confidence`.
- **reasons** (template strings built from the breakdown; max 4): biggest earning slices ("Earns about ₹X/year on Amazon & Flipkart"), fee story ("No annual fee at your spend level — waived above ₹Y/year"), UPI/RuPay, EMI terms, lounge.
- **caveats**: monthly caps applied; estimate assumptions; score unknown; "Approval and limit are decided by the issuer"; fee above comfort (relaxed matches).
- **confidence**: `high` if both margins ≥ 7 and score known; `low` if score unknown or any margin = 3; else `medium`.

### 2.7 Fewer than 3 results
If fewer than 3 cards pass all hard filters, append "fee-relaxed" candidates (eligible but over the fee tolerance), scored the same way, flagged with a caveat, and set `closestMatches=true`. Never include cards that fail income or credit-score eligibility. If still zero results: return an empty list and a helpful message (build credit history, raise income band, relax fee preference).

## 3. Selling proposition & redirect
Each result's `applyUrl` is `/v1/redirect/{cardId}?sessionId={id}`. The server verifies `card.active`, logs `click_events`, then 302s to `cards.apply_url`. The allow-list = the set of hosts present in active cards' `apply_url` (prevents open redirect). The UI shows cashback highlights and the "Apply on issuer site" button; disclaimers are visible.

## 4. Extensibility (F1)
The questionnaire file, the card schema and the engine weights are data/config. A second product (debit card, insurance) = new questionnaire + catalogue + an engine variant behind the same interface (`ProductEngine`). Don't build this now; just don't hard-code "credit card" in module names where avoidable (use `catalog`, `recommendation`).
