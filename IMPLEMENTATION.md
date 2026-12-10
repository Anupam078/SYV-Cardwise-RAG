# CardWise — Implementation Record

> **Purpose:** a living record of *what was built, why, and how it works*, written for someone new to RAG. The coding agent updates this file after every stage (see `.github/copilot-instructions.md`). Read sections 1–3 for the big picture, 4 for decisions, 5 for the build story, 6–10 for operation.
> Status legend: ⬜ not started · 🟨 in progress · ✅ done. Last updated: 2026-12-10

## 1. What this project is
CardWise is a chatbot that asks 9–10 short questions (income, spend, shopping habits, fee comfort…) and recommends the best-fit credit cards, with an estimated yearly ₹ benefit, reasons, caveats, an AI-written explanation, FAQ answers and an "Apply" link. **All card data is fictional sample data.**
It exists to demonstrate a *reliable* AI recommender: the numbers and ranking come from plain code; the AI only talks and explains, and only from facts it is given.

## 2. Architecture at a glance
```mermaid
flowchart LR
  B[Browser - Next.js static site] -->|HTTPS REST + SSE| API[Node API - Fastify - public]
  API -->|internal HTTP + token| AI[Python AI service - FastAPI - private]
  AI --> OL[Ollama - chat + embeddings]
  API --- DATA[(data/*.json - cards, questions, glossary)]
  AI --- DATA
```
| Piece | Language | Current S1 implementation | Must it be up? |
|---|---|---|---|
| Web | Next.js (static export) | Static landing-page scaffold, successfully exported to `apps/web/out/`; no chat API client yet. | yes to serve the static page |
| Node API | TypeScript / Fastify | Validated JSON data, catalogue routes, questionnaire parsers/state machine, recommendation engine, in-memory sessions, Apply redirect, health/readiness and security middleware. Does not call AI yet. | yes for the API flow |
| AI service | Python / FastAPI | Health-only scaffold on port 8000. | no for the deterministic API |
| Ollama | — | Not connected or required in S1. | no |
**There is no database** in the demo profile: cards are read from JSON and sessions live in memory. The vector index is a future AI-service component and is not implemented yet. Each store has a planned interface seam so Postgres/pgvector can replace it (see `docs/09` §7).

**Implemented through S1:** the Node API loads and validates the JSON catalogue and questionnaire, runs the deterministic questionnaire/recommendation flow, stores sessions in memory, and redirects to sample Apply URLs. The web app is currently a static-export scaffold, not the chat UI. The Python service currently exposes only `/health`; there is no RAG, Ollama integration, or Node-to-AI call yet. Those remain later stages.

## 3. How one conversation flows (plain English)
1. `POST /v1/sessions` creates a UUID session and returns question 1 from `data/questionnaire.json`.
2. `POST /v1/sessions/:id/messages` accepts exactly one structured answer or text. Structured answers are validated against the current question. Text is mapped by deterministic option-label and amount parsers; “back” and “start over” are recognized. Unmatched text returns the same question with a `clarify` turn; no AI extraction is wired in yet.
3. The pure TypeScript state machine asks the configured 9 questions for a non-online shopper or 10 for an online shopper. It validates multi-select limits, supports Back, and drops the platforms answer if the online-shopper answer changes to “no”.
4. `GET /v1/sessions/:id/recommendations` runs the deterministic engine. It applies income, credit-score and fee filters, estimates rewards and fees, scores eligible cards, and returns up to 3 results with templated reasons and caveats.
5. `GET /v1/redirect/:cardId?sessionId=...` logs a JSON click event and returns a 302 to the seeded sample URL. The URL must use HTTPS and a host in the catalogue.
6. There is no FAQ, explanation stream, AI fallback or UI-driven conversation in S1. The Next.js site is only a static-export scaffold; these are later stages.

## 3b. Concepts used (glossary)
- **Embedding:** a list of numbers representing the meaning of a text; similar meanings → similar numbers.
- **Cosine similarity:** how alike two embeddings are (about 0.4–0.5 unrelated, 0.7+ close, in our model).
- **Chunk:** a small piece of card information (fees, rewards, eligibility…) stored with its embedding.
- **RAG:** find the most relevant chunks first, then make the model answer *using only them*.
- **Grounding check:** code that verifies the model's numbers exist in the supplied facts (and belong to the right card).
- **Structured output:** forcing the model to answer in a JSON shape we can validate.
- **SSE:** a one-way stream from server to browser, used to show the explanation as it arrives.
- **Circuit breaker:** after repeated failures stop calling the AI for a while and use fallbacks.

## 4. Decision log
| ID | Date | Decision | Why | Alternatives rejected | Status |
|---|---|---|---|---|---|
| D-001 | 2026-12-10 | **Deterministic core, LLM at the edges** | Ranking and money numbers must be reproducible and auditable; small CPU models hallucinate | LLM agent picks cards; LLM-generated questions | Accepted |
| D-002 | 2026-12-10 | **Hybrid: Node product API + Python AI service** | Node is the company backend (web, mobile, admin share it); Python has the best AI ecosystem and is what the developer wants to learn | All-Node; all-Python | Accepted |
| D-003 | 2026-12-10 | **FastAPI + Pydantic v2; hand-written RAG (no LangChain/LlamaIndex)** | Tiny corpus (~90 chunks), need full control of checks/timeouts, and the code teaches how RAG works | LangChain, LlamaIndex, Haystack | Accepted (revisit if PDFs/many docs) |
| D-004 | 2026-12-10 | **Ollama, accessed only from the AI service**; deploy model `qwen2.5:3b-instruct`; embeddings `nomic-embed-text` | Brief requires Ollama. Measured on the dev laptop: llama3.1 8B ≈ 7.7 tok/s (58%/42% CPU/GPU split, 10.9 s cold load) vs phi3 3.8B ≈ 21 tok/s. Render has no GPU, so small models only | llama3.1 8B (too slow), hosted LLM APIs (against brief) | Accepted; confirm by eval |
| D-005 | 2026-12-10 | **Embedding prefixes + retrieval cutoffs** (`search_document:`/`search_query:`; abs ≥ 0.55; relative ≤ 0.12 below best; ≤ 2 chunks/card unfiltered) | Experiments: real queries scored 0.60–0.73, off-topic 0.50, in-domain noise 0.66–0.8 | Single fixed threshold 0.45 | Accepted; tune with eval |
| D-006 | 2026-12-10 | **FAQ limited to definitions and single-card facts; "which/best/compare" → canned pointer** | Experiment: top-k truncated the lounge list (2 of 5 cards) and phi3 swapped 2 ↔ 16 visits between cards | Let the LLM answer list questions | Accepted |
| D-007 | 2026-12-10 | **Grounding check = number membership + entity-scoped** | Plain membership would have passed the swapped answer | Membership only | Accepted |
| D-008 | 2026-12-10 | **Demo profile: no database** (JSON catalogue, in-memory sessions, in-memory vector index behind interfaces) | Deploy-tonight deadline; fewer moving parts | Postgres + pgvector + Drizzle now | Accepted for demo; restore later |
| D-009 | 2026-12-10 | **Next.js static export on Render Static Site** | Free, no cold start, nothing to operate | Next.js SSR service | Accepted |
| D-010 | 2026-12-10 | **Sessions in memory, single API instance** | No DB tonight | Client-held state; Redis | Accepted for demo |
| D-011 | 2026-12-10 | **Render topology + LLM Plans A/B/C** (Ollama on Render / laptop tunnel / AI off) | Render CPU-only and Ollama needs a paid plan with a disk; deterministic product deploys first | Ollama on free tier (not possible) | Accepted |
| D-012 | 2026-12-10 | **Fictional sample card data** | Avoid presenting invented rates as real offers | Real cards (can't verify) | Accepted |
| D-013 | 2026-12-10 | **Questionnaire = 10 questions; engine weights per docs/04; Python prototype is the test oracle** | Covers the discussion document's topics; "Limit" is covered by income + score + spend | Separate "desired limit" question | Accepted |
| D-014 | 2026-12-10 | **Python 3.13** | Matches the developer machine | 3.12 | Accepted |
| D-015 | 2026-12-10 | **Pin the JavaScript toolchain and commit both lockfiles** (`pnpm@10.28.1`; exact package versions; `pnpm-lock.yaml` and `services/ai/uv.lock`) | Reproducible installs matter across the API/web workspaces and Python service; versions were checked against current package metadata and framework docs | Floating dependency ranges; npm workspace; one package manager for both languages | Accepted |
| D-016 | 2026-12-10 | **Create a minimal new `services/ai` uv project rather than assume the documented project exists** | The tracked workspace had no `services/ai`, `pyproject.toml`, or `learn/` directory. S0 needs a health-checkable Python service; this scaffold does not pretend the RAG learning scripts exist | Skip the S0 Python health gate; create placeholder learning scripts | Accepted; S2 must implement chunking from the documented behavior |
| D-017 | 2026-12-10 | **Use Tailwind CSS 3.4 for the static web scaffold** | Small App Router static export with conventional PostCSS setup; no v4-only features are needed tonight | Tailwind v4 configuration migration during scaffolding | Accepted; revisit only if a later UI task needs v4 |
| D-018 | 2026-12-10 | **Use `corepack pnpm` in commands and npm scripts** | The machine had Corepack but no `pnpm` executable on PATH. Calling the package-manager shim explicitly works in Windows PowerShell and keeps the selected pnpm version pinned | Install pnpm globally or rely on a PATH shim that is absent | Accepted |
| D-019 | 2026-12-10 | **Use Fastify's Zod type provider for route validation and serialization** | Route inputs and outputs are validated from the shared Zod models without duplicating JSON Schema definitions | Hand-written schemas or manual validation in each handler | Accepted |
| D-020 | 2026-12-10 | **Resolve numeric free-text answers against ordered questionnaire bands after trying exact labels** | The data has inclusive range endpoints that overlap at 50k and 1L. Exact option labels win; otherwise the first matching documented band is selected (`40k` → `25k_50k`, `1 lakh` → `50k_100k`) | Ask the AI to interpret even simple numeric text; add overlapping range heuristics | Accepted |
| D-021 | 2026-12-10 | **Use Python-compatible ties-to-even rounding for engine outputs, then sort by unrounded net value** | The golden reference uses Python `round`; JavaScript's `Math.round` differed by ₹1 for halfway values. Ranking must use the exact net value before its display rounding | Always round half up; sort by the rounded display value | Accepted |
| D-022 | 2026-12-10 | **Keep sessions in a Map with the specified two-hour TTL and 1,000-session cap** | Matches the demo-profile storage seam and supports one API instance without introducing a database | Browser-only state, Postgres tonight, unbounded Map | Accepted for demo |
| D-023 | 2026-12-10 | **Keep unrecognized text out of storage/logs and return a deterministic clarify turn** | S1 has no extractor; not retaining raw input avoids unnecessary sensitive text handling and the UI can still offer valid options | Store conversation history; return a server error | Accepted until S3 |
| D-024 | 2026-12-10 | **Validate redirects against HTTPS and the host set in the sample catalogue** | The URL comes only from the validated catalogue, not from request input; the allow-list blocks open redirects | Accept a destination query parameter | Accepted |
| D-025 | 2026-12-10 | **Explicitly allow pnpm to run esbuild's install script** | pnpm blocked this dependency's binary setup by default, which would prevent local test/build tooling from launching reliably | Ignore all lifecycle scripts; approve scripts interactively | Accepted; only esbuild is allowed in `pnpm-workspace.yaml` |

## 5. Build journal
Each entry: **Goal · What was built · Files · Commands run · Problems & fixes · Tests · Gate result · Next.**

### S0 — Scaffold ✅
- **Goal:** create the pnpm monorepo, a Fastify API, shared Zod package, Next.js static export, and establish the uv AI service with a health route.
- **Built:** root scripts and TypeScript config; exact package versions and lockfiles; API and web workspaces; shared package; Python 3.13/FastAPI package and `GET /health`; service `.env.example` files; README scaffold. The web landing page visibly marks the fictional data as sample data.
- **Files:** root `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `tsconfig.base.json`, `eslint.config.mjs`, `README.md`; `apps/api/**`; `apps/web/**`; `packages/shared/**`; `services/ai/pyproject.toml`, `services/ai/uv.lock`, `services/ai/src/cardwise_ai/**`, `services/ai/tests/test_health.py`; `.env.example` files.
- **Commands run:** `corepack pnpm install`; `corepack pnpm test`; `corepack pnpm --filter @cardwise/web build`; `corepack pnpm build`; from `services/ai`, `uv run pytest` and `uv run ruff check .`; started API and AI services and called their `/health` endpoints with `Invoke-RestMethod`.
- **Problems & fixes:** bare `pnpm` was not on PATH, so root scripts and Windows instructions invoke `corepack pnpm`. pnpm initially blocked esbuild's install script; explicitly allowed esbuild as a workspace build dependency. The expected AI project/learning scripts were absent, so a minimal Python project was created; no learning scripts were fabricated.
- **Tests/results:** workspace install succeeded; API health returned `{"status":"ok"}` on port 8080; AI health returned `{"status":"ok"}` on port 8000; Python health test passed and Ruff reported all checks passed; static Next build generated `apps/web/out/`; full workspace `corepack pnpm build` passed.
- **Gate:** ✅ passed. Python service is only a health scaffold, not the S2 AI service.
- **Next:** S2 is explicitly not started.

### S1 — Node deterministic core ✅
- **Goal:** validate/load seed data, implement catalogues, questionnaire and parsers, deterministic scoring, sessions, API routes, and the AI-off API flow.
- **Built:** strict Zod validation of both JSON inputs at API startup; `CardRepository`/`JsonCardRepository`; pure questionnaire state machine with conditional questions, edit/back handling, dependent-answer removal and limits; deterministic label/numeric/back/restart parsing; pure recommendation engine with fee/eligibility filters, reward estimates, breakdowns, reasons/caveats and Python-compatible rounding; `SessionStore`/`MemorySessionStore` with a two-hour TTL and 1,000-session cap; cards/session/recommendation/redirect routes, request IDs, error envelope, CORS, Helmet, rate limiting, `/health` and `/ready`.
- **Files:** `packages/shared/src/index.ts`; `apps/api/src/app.ts`, `apps/api/src/config/env.ts`, `apps/api/src/modules/catalog/**`, `apps/api/src/modules/questionnaire/**`, `apps/api/src/modules/recommendation/**`, `apps/api/src/modules/sessions/**`, `apps/api/src/modules/redirect/**`; `apps/api/test/**`.
- **Commands run:** `corepack pnpm test`; `corepack pnpm lint`; `corepack pnpm typecheck`; `corepack pnpm build`; `corepack pnpm --filter @cardwise/web build`; `Push-Location services/ai; uv run pytest; uv run ruff check .; Pop-Location`; live PowerShell calls to both health endpoints and a 10-question session with `AI_ENABLED=false`.
- **Problems & fixes:** initial npm-style JavaScript rounding differed from the Python reference by ₹1 on halfway values; changed to ties-to-even and kept exact net values for sorting. Fastify represents an absent JSON body as `null`, so create/back accept an empty JSON object; PowerShell flow verification sends `{}` with `Content-Type: application/json`. Response/type errors found in the initial check were corrected before the final gate.
- **Tests/results:** all 23 Vitest tests passed, including all 10 golden personas (same ranking and score within ±1.0), a 10-question online flow, a 9-question non-online flow, deterministic text/clarify/restart, redirect, and session expiry/cap cases. Node lint and typecheck passed. Python pytest passed (1 test); Ruff passed. A live PowerShell run answered 10 questions with AI disabled and returned recommendations.
- **Gate:** ✅ passed. The full in-browser experience, FAQ, AI integration and grounded explanations are not part of S1.
- **Next:** S2, only when requested.
### S2 — Python AI service ⬜
<!-- AGENT -->
### S3 — Integration ⬜
<!-- AGENT -->
### S4 — Web UI ⬜
<!-- AGENT -->
### S5 — Containers & Render config ⬜
<!-- AGENT -->
### S6 — Deploy ⬜
<!-- AGENT -->
### S7 — Polish & final acceptance ⬜
<!-- AGENT -->

## 6. How to run locally
Prerequisites: Node.js 24 with Corepack, Python 3.13, and uv. All commands below run in PowerShell from the repository root.

```powershell
corepack pnpm install
uv sync --project services/ai --all-groups
corepack pnpm test
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm build
Push-Location services/ai
uv run pytest
uv run ruff check .
Pop-Location
```

Start each service in its own PowerShell terminal:

```powershell
$env:PORT = '8080'
$env:AI_ENABLED = 'false'
corepack pnpm dev:api
```

```powershell
$env:PORT = '8000'
uv run --project services/ai python -m cardwise_ai
```

```powershell
$env:NEXT_PUBLIC_API_BASE_URL = 'http://localhost:8080'
corepack pnpm dev:web
```

The web page is only a scaffold and does not call the API yet. Verify the current health routes with:

```powershell
Invoke-RestMethod -Uri 'http://localhost:8080/health'
Invoke-RestMethod -Uri 'http://localhost:8000/health'
Invoke-RestMethod -Uri 'http://localhost:8080/ready'
```

The API defaults to `AI_ENABLED=false`; it does not make AI calls in S1. `DATA_DIR` defaults to the repository `data` directory. `.env.example` files list intended settings; the Node app currently reads environment variables supplied by the process, not `.env` files.

## 7. API reference
All public product endpoints below are on the Fastify API. Requests and responses are Zod-validated. Errors use `{ "error": { "code", "message", "requestId" } }`.

| Method & path | Current behavior |
|---|---|
| `GET /health` | `200 { "status": "ok" }` |
| `GET /ready` | `200 { "status": "ready" }` |
| `GET /v1/cards` | Validated seed catalogue |
| `GET /v1/cards/:id` | One card; 404 error envelope if unknown |
| `POST /v1/sessions` | Empty JSON object `{}`; returns `{sessionId, turn}` with the first question |
| `POST /v1/sessions/:id/messages` | Exactly one of `{answer:{questionId,value}}` or `{text}`. Unmatched text returns a `clarify` turn. |
| `POST /v1/sessions/:id/back` | Removes the latest answered question |
| `GET /v1/sessions/:id/recommendations` | Deterministic top results once the questionnaire is complete; 409 before completion |
| `GET /v1/redirect/:cardId?sessionId=...` | Logs a click event and responds with a 302 to the seeded HTTPS Apply URL |

Question turns have `{type, botMessage, question, progress:{current,total}}`; the final turn has `type:"complete"`. Recommendation envelopes have `{engineVersion, closestMatches, disclaimer, results}`. Sessions are held in a per-process Map and disappear on restart.

The Python service currently implements only `GET /health` (`200 {"status":"ok"}`). Internal AI contracts, auth, `/ready`, extraction, FAQ and explanation streaming have not been implemented yet.

| Environment variable | Used by now | Default / purpose |
|---|---|---|
| `PORT` | API and Python health service | API `8080`; Python `8000` |
| `DATA_DIR` | API | Repository `data` folder |
| `CORS_ORIGINS` | API | `http://localhost:3000`; comma-separated allowed origins |
| `AI_ENABLED` | API config only | `false`; S1 does not call AI |
| `NEXT_PUBLIC_API_BASE_URL` | Web build config only | `http://localhost:8080`; the scaffold does not call it yet |
| `APP_ENV`, `INTERNAL_TOKEN`, `OLLAMA_BASE_URL`, `CHAT_MODEL`, `EMBED_MODEL` | Not consumed yet | Reserved for later AI-service stages; names are listed in `services/ai/.env.example` |

## 8. The recommendation engine explained
The engine is a pure TypeScript function in `apps/api/src/modules/recommendation/engine.ts`. It first uses the midpoint of the selected monthly-spend band and splits that spend into the configured online, category, UPI and remaining-spend slices. Each card earns its seeded reward rate on each slice; monthly caps apply, and overflow earns the card's base rate. The yearly benefit is 12 times the monthly reward total. Annual fee waivers are applied before net value; joining fee remains a separate display/filter value. Income, credit-score and fee checks run before scoring.

For `student_new` from `data/personas.golden.json`, monthly spend is represented by the ₹6,000 midpoint of `under_10k`. Orbit First Credit has a 0.5% flat rate and no fee, and the profile passes its no-score eligibility rule. Supported spend earns about ₹27 each month, or ₹324 per year; the score is 85.0 (value 45 + fee fit 15 + cashback fit 15 + feature fit 7 + eligibility margin 3). The engine sorts by score, then exact net yearly value, then card ID, and returns at most three cards. This estimate is not a promise of issuer approval or credit limit.

For full definitions of allocations, caps, filters, score weights and tie-breaking, see [`docs/04-QUESTIONNAIRE-AND-ENGINE-SPEC.md`](docs/04-QUESTIONNAIRE-AND-ENGINE-SPEC.md).

## 9. The RAG pipeline explained
Not implemented at S0/S1. The expected `services/ai/learn/03_in_memory_rag.py` and the `services/ai/learn/` directory were not present in the tracked workspace. The Python service currently has no chunker, embeddings, vector/keyword index, retriever, prompt, grounding check, or streaming endpoint. Do not treat the health scaffold as a functioning RAG system. S2 must implement the demo-profile behavior from `docs/05` and `docs/09`; the 2↔16 lounge-visit grounding failure remains an explicit test requirement.

## 10. Deployment record
<!-- AGENT: Render services created, plans/sizes, env var NAMES (never values), URLs, order followed, issues hit and fixes, measured latencies (extract / faq / explanation), Plan A/B/C used -->

## 11. Known limitations & next steps
- The web app is a scaffold, not the chat UI; it does not call the Node API yet.
- The Python service only has `/health`; there is no AI integration, RAG, Ollama client, FAQ or explanation stream. The documented `learn/` scripts were absent from the source workspace.
- Free text currently supports deterministic option/amount parsing only; otherwise it asks the user to choose an option.
- All card data is fictional sample data. Sessions and rate limits are process-local; sessions are lost on restart and do not support multiple API instances.
- No raw user profile text is stored in this stage. PII redaction, AI auth and internal service communication are later integration requirements.
- Postgres/pgvector, multi-instance sessions, AI/RAG, chat UI, deployment, administration, mobile and AWS remain out of scope until later stages.

## 12. Demo script
See `docs/09-DEMO-PROFILE.md` §6; <!-- AGENT: adjust to the real UI labels -->
