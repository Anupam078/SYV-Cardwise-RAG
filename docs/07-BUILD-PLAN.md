# 07 — Build Plan (build-together order)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

We build in this order so you learn RAG early and the product stays shippable. Each phase has: **learn**, **build**, **done when**, and an optional **prompt** (usable with Claude in chat, or any coding agent that reads `AGENTS.md`). Work one phase at a time; commit after each.

| # | Phase | Language | You learn | Done when |
|---|---|---|---|---|
| 0 | Scaffold | both | monorepo with two toolchains | both services start; CI green |
| 1 | **RAG foundations** (no DB) | Python | LLM call, embeddings, cosine similarity, chunking, in-memory RAG, grounding | `learn/01–03` scripts answer card questions from retrieved chunks |
| 2 | Data layer | Node | schema, migrations, seeding, catalogue API | `seed` loads 12 cards; `GET /v1/cards` works |
| 3 | **pgvector RAG** | Python | ingestion, HNSW index, SQL similarity search, full-text fallback | `ingest` is idempotent; `search` returns right chunks |
| 4 | **AI service API** | Python | FastAPI, Pydantic schemas, structured output, SSE, sentence-gated grounding, timeouts | `/v1/extract`, `/v1/faq`, `/v1/explain/stream` pass tests with Fake and real Ollama |
| 5 | Recommendation engine | Node | pure functions, scoring, golden tests | all 10 personas match the reference |
| 6 | Questionnaire + sessions + redirect | Node | state machine, REST design | full flow via curl, **no AI needed** |
| 7 | **Integration** | Node | AI client, circuit breaker, fallbacks, PII redaction, contract tests | works with AI on, AI off, Ollama off |
| 8 | Web UI | Next.js | (vibe-coded against the API contract) | happy path in the browser |
| 9 | Hardening | both | security headers, rate limit, logging, retention | `docs/08` scenarios pass |
| 10 | Docker + Render | both | containers, private networking, smoke test | live URL; smoke green |
| 11+ | Post-MVP | | | admin portal, React Native, AWS |

---
## Phase 0 — Scaffold
**Build:** pnpm workspace (`apps/api`, `apps/web` placeholder, `packages/shared`); `services/ai` as a **uv** project (Python 3.12+, `pyproject.toml`, `uv.lock`, ruff, mypy, pytest); Node TS strict + ESLint/Prettier + Vitest; Fastify `/health`; FastAPI `/health`; `infra/docker-compose.yml` with `pgvector/pgvector`; `.env.example` files; `contracts/ai/` folder; GitHub Actions with node + python jobs; `docs/DECISIONS-LOG.md`.
**Done when:** `docker compose up -d`, `pnpm --filter api dev`, and `uv run uvicorn cardwise_ai.main:app --reload` (in `services/ai`) both answer `/health`; all linters/tests pass.
**Prompt:** *Read AGENTS.md and docs/02, docs/03 §3, docs/06 §2, §5. Implement Phase 0 only. Plan first.*

## Phase 1 — RAG foundations in Python (no DB)
**Learn:** an LLM is a function behind an HTTP call; an embedding is a vector; "similar meaning" = cosine similarity; RAG = retrieve relevant text, then make the model answer *from it*.
**Build (`services/ai/learn/`):**
1. `01_hello_ollama.py` — chat call, time it, then stop Ollama and see the failure.
2. `02_embeddings_and_cosine.py` — embed a few sentences, compute cosine similarity by hand, see which are "close".
3. `03_in_memory_rag.py` — read `data/cards.seed.json`, make chunks (docs/05 §2), embed, keep vectors in a list, retrieve top-k for a question, build the grounded prompt, answer; print sources.
**Done when:** "Which card is good for fuel?" and "What is the joining fee of X?" retrieve the right chunks and the answers match the data; an out-of-scope question gets "I don't have that information".
**Prompt:** *Read docs/05 §1–§4 and data/cards.seed.json. We are doing Phase 1: create the three learn/ scripts one at a time; explain each step before showing code.*

## Phase 2 — Data layer (Node)
**Build:** Drizzle schema for all tables in docs/03 §4 (incl. `vector(768)`, HNSW, GIN indexes; first migration enables the `vector` extension); `db:migrate`; Zod schemas in `packages/shared`; `seed.ts` (Zod-validates `data/cards.seed.json`, idempotent upsert); catalogue repo + `GET /v1/cards`, `/v1/cards/:id`; error envelope; real `/ready` DB check; create `api_rw` / `ai_rw` roles (or log the single-role shortcut).
**Done when:** seeding twice gives 12 rows; integration tests pass.

## Phase 3 — pgvector RAG (Python)
**Learn:** why vectors live in Postgres, HNSW index, cosine operator `<=>`, content hashing for idempotent ingestion, hybrid fallback to full-text.
**Build:** `rag/chunker.py`, `rag/db.py` (async pool + pgvector registration), `rag/ingest.py` (CLI), `rag/retriever.py`, `POST /v1/search` later in Phase 4; tests with FakeProvider (deterministic embeddings) against the compose Postgres.
**Done when:** `uv run python -m cardwise_ai.ingest` run twice → second run reports "0 added"; searches return correct chunks; stopping the embedder falls back to full-text.

## Phase 4 — AI service API (Python)
**Learn:** FastAPI + Pydantic; JSON-schema structured outputs; timeouts and semaphores; SSE; verifying LLM output in code.
**Build, in order (commit each):** (1) `LLMProvider`, `OllamaProvider`, wrappers, `FakeProvider`, `/ready`, warm-up, token auth; (2) `checks/grounding.py` + unit tests; (3) `POST /v1/extract`; (4) `POST /v1/faq`; (5) `POST /v1/explain/stream` with sentence gating; (6) `POST /v1/search`; (7) `scripts/eval_llm.py` → record model choice in DECISIONS-LOG; (8) write `contracts/ai/*.json` examples.
**Done when:** all pytest suites pass with FakeProvider; manual `curl` against real Ollama works; killing Ollama makes endpoints return failures quickly (no hangs).

## Phase 5 — Recommendation engine (Node, pure)
**Build:** exactly docs/04 §2; constants in one file; reasons/caveats templating; unit tests for every formula and table; golden test over `data/personas.golden.json`; cross-check with `python3 docs/reference/engine_prototype.py`.
**Done when:** 10/10 personas match top-3 ids and scores ±1.0; the module imports nothing from db/fastify/network.

## Phase 6 — Questionnaire + sessions + redirect (Node)
**Build:** pure state machine reading `data/questionnaire.json` (Zod-validated); deterministic text parsers ("40k", "₹40,000", "1 lakh", option labels, back/restart); sessions service/routes; persist recommendations with `engine_version`; redirect with allow-list + click log; free text with no AI yet → `clarify` turn.
**Done when:** scripted flow for two personas yields the expected top-1; 9 vs 10 question paths; back works. **The product now works with no AI at all.**

## Phase 7 — Integration (Node ↔ Python)
**Build:** `ai-client` (interface, `HttpAiClient`, `FakeAiClient`, breaker, timeouts, request-ID + token headers); Zod mirrors of internal schemas in `packages/shared`; chat orchestrator (parse → AI extract → clarify/faq/off_topic); explanation SSE relay + template fallback; Node-side full-text FAQ fallback; PII redaction; `/ready` reporting `ai`/`llm`; contract tests against `contracts/ai/*.json`.
**Done when:** scenarios in docs/08 pass with (a) AI+Ollama up, (b) AI service stopped, (c) AI up but Ollama stopped.

## Phase 8 — Web UI (vibe-coded)
We give you: the public API contract (docs/03 §5.1), UX requirements (docs/01 §4–5), and a ready-made prompt for your vibe-coding tool. Rules: UI only, types from `packages/shared`, sample-data banner, estimate wording, SSE streaming with fallback, accessibility basics.
**Done when:** both flows work in the browser, including with the AI service stopped.

## Phase 9 — Hardening
helmet, CORS allow-list, rate limiting, body limits, error-envelope audit, log redaction, 30-day retention script, dependency audit (`pnpm audit`, `pip-audit`), README, and every scenario in docs/08 §2.

## Phase 10 — Docker + Render
Dockerfiles (api, ai, web, ollama), `infra/render/render.yaml` per docs/06 (validate against Render's current Blueprint spec and plan names), `scripts/smoke.sh`, record chosen plans and measured latency in DECISIONS-LOG. Deploy steps are done by you; I give exact instructions.

## Post-MVP backlog
Admin portal · React Native app · lead capture with consent · other products (debit card, insurance, loans, compliance) · AWS migration · GPU/managed LLM provider · real catalogue ingestion with verification · LlamaIndex evaluation if document types grow · ML-based ranking (Python) with deterministic fallback.
