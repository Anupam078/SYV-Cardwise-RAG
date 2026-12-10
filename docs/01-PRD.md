# 01 — Product Requirements (MVP)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

## 1. Summary
**CardWise** is a chatbot that asks a user 9–10 short questions, then recommends the best-fit credit cards with a clear "why", an estimated yearly ₹ benefit, and an "Apply" button that redirects to the card issuer/partner. It combines a **guided checklist** (static, deterministic, Node.js) with **RAG-powered Q&A and explanations** (dynamic, Python AI service + Ollama) over a credit-card repository. Architecture: see `02` D14 and `03`.

Source: `Financial_Product_ai_dIscussion.docx` (credit card example flow) + project brief. Stack rationale: `02-TECH-STACK-DECISIONS.md`.

## 2. Users & jobs
- **Primary — retail user (B2C):** "Tell me which credit card suits my spending, and let me apply."
- **Secondary — business/admin (later):** maintain the card catalogue, see leads/clicks.

## 3. Goals / non-goals
**Goals (MVP)**
1. Complete a 9–10 question guided flow in < 3 minutes.
2. Return top 3 cards, ranked, with reasons, estimated annual benefit and fees.
3. Let the user ask free-text questions mid-flow ("what is a fee waiver?") and get grounded answers.
4. "Apply" redirect with click tracking.
5. Work (degraded but correct) when the LLM is slow or down.
6. Deployable on Render with Ollama; portable to AWS.

**Non-goals (MVP):** user accounts/login, real card data, real credit bureau checks, payments, personal-data lead forms, admin portal UI, React Native app, other products (debit/insurance/compliance), multi-language.

## 4. User flow
1. Landing → disclaimer + "Start" (sample-data banner visible).
2. Bot greets and asks Question 1 with quick-reply buttons. User may click **or type**.
3. Questions 2–10 (conditional question skipped when not applicable). Progress indicator "Question 4 of 10".
4. At any time the user may ask a free-text question → answered via RAG → bot returns to the pending question.
5. After the last answer: result screen with top 3 cards (and "closest matches" if none fully qualify).
6. Each card shows: name/issuer/network, fees, estimated net annual benefit, cashback highlights, reasons ("why this card"), AI explanation (streams in), **Apply** button.
7. "Start over" resets the session.

## 5. Functional requirements
| ID | Requirement | Priority |
|---|---|---|
| FR-1 | Create a session and receive the first question. | Must |
| FR-2 | Questions come from `data/questionnaire.json`, in order, honoring `askIf`. | Must |
| FR-3 | Accept answers as option selections **or** free text; free text is parsed deterministically first (Node), then by the AI service's extraction endpoint, with a re-ask on low confidence. | Must |
| FR-4 | Validate every answer against the question's options; invalid → clarify. | Must |
| FR-5 | Allow "go back / change my previous answer". | Should |
| FR-6 | Compute recommendations with the deterministic engine; same input → same output. | Must |
| FR-7 | Return top 3 with score, ₹ estimate breakdown, reasons, caveats. | Must |
| FR-8 | Stream an LLM explanation per card (AI service), grounded in retrieved chunks and verified sentence-by-sentence; template fallback on timeout/failure/unverified numbers. | Must |
| FR-9 | FAQ/dynamic Q&A via the AI service's RAG over card chunks + glossary; refuse off-topic politely. | Must |
| FR-10 | `GET /v1/redirect/:cardId` logs a click and 302s to an allow-listed URL. | Must |
| FR-11 | Public catalogue endpoints (`/v1/cards`). | Should |
| FR-12 | Health/readiness endpoints; readiness reports LLM status without failing. | Must |
| FR-13 | Disclaimer + sample-data banner on every result. | Must |
| FR-14 | Two idempotent commands: Node `seed` (JSON → `cards`) and Python `ingest` (`cards` + glossary → chunks → embeddings → `card_chunks`). | Must |
| FR-15 | The AI service is internal only (private network + shared-secret header); the browser never calls it. | Must |

## 5b. Non-functional requirements
- **Reliability:** recommendation endpoint p95 < 500 ms without LLM; AI-service budgets: extraction 8 s, FAQ 20 s, explanation 20 s; Node adds a circuit breaker; concurrency capped at the Ollama server; no unhandled promise rejections; graceful shutdown.
- **Determinism:** golden tests pin the engine behaviour.
- **Security/privacy:** no PII collected; CORS allow-list; rate limiting; helmet headers; input size limits; redirect allow-list; secrets via env.
- **Observability:** structured logs in both services with a propagated request ID; log LLM latency, fallbacks, engine version. Never log raw user free-text beyond a truncated, non-identifying form (assume it could contain PII).
- **Portability:** Docker images for api, ai, web and ollama; no Render-specific code outside `infra/render`.
- **Accessibility:** keyboard-usable chat, ARIA live region for new messages, color contrast AA.

## 6. Success metrics (MVP demo)
- ≥ 95% of sessions that start finish the flow in testing.
- 100% of golden persona tests pass.
- Degraded mode (Ollama stopped) still produces recommendations.
- LLM JSON-extraction validity ≥ 90% on the persona set (informational).

## 7. Future (not in MVP)
Admin portal (Next.js) · React Native app · debit card/insurance/loan/compliance products reusing the same engine · lead capture with consent · AWS migration · GPU/managed LLM · learned ranking.
