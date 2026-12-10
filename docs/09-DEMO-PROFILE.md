# 09 — Demo Profile (deploy-tonight scope) — AUTHORITATIVE

**Precedence:** this document overrides docs 01–08 wherever they conflict. Docs 01–08 remain the production target; every cut below keeps its seam (an interface) so the production version can be dropped in later.

## 1. Goal
A public URL where a visitor can: start the chat → answer 9–10 questions (buttons or typing) → see the top-3 cards with ₹ estimates, reasons and caveats → read a streamed AI explanation (or a clean template fallback) → ask a FAQ ("what is a fee waiver?") → click Apply (redirect). It must still work end-to-end if the AI service/Ollama is slow or down.

## 2. What changes vs docs 01–08
| Area | Full docs | Tonight | Seam to restore later |
|---|---|---|---|
| Database | Postgres + pgvector + Drizzle + migrations + DB roles | **None** | Implement Postgres versions of `CardRepository`, `SessionStore`, `VectorIndex` |
| Catalogue | `cards` table | `JsonCardRepository` reads `data/cards.seed.json` (Zod-validated at startup) | `PgCardRepository` |
| Sessions | `sessions`/`messages` tables | `MemorySessionStore` (Map, TTL 2 h, cap 1000). Restart loses sessions → client starts a new one on 404. **Single API instance only.** | `PgSessionStore` |
| Click tracking | `click_events` | JSON log line to stdout | table + dashboard |
| Vector index | `card_chunks` + HNSW | In-memory list built at AI-service start; keyword fallback until embeddings ready | `PgVectorIndex` + `ingest` CLI |
| `/ready` (AI) | `{db, ollama, models}` | `{index: "ready"\|"keyword_only"\|"building", ollama, models}` | add `db` |
| Web hosting | Node/Docker web service | **Render Static Site** (Next.js `output: 'export'`) | SSR if needed |
| CI, mypy, Playwright, retention job, role setup | specified | **Cut** | restore per docs/06, 08 |
| Public API & internal AI API contracts | docs/03 §5 | **Unchanged** (same paths, same payloads) | — |
| Questionnaire, engine, grounding, fallbacks, security basics | specified | **Unchanged** | — |

Tech decisions otherwise as docs/02 (Node + Fastify + Zod; Python + FastAPI + Pydantic; hand-built RAG; Ollama).
Models: `CHAT_MODEL` default `qwen2.5:3b-instruct`, `EMBED_MODEL=nomic-embed-text`; both via env. Local dev may use whichever model is pulled (e.g. `phi3:latest`).

## 3. Demo-profile RAG behaviour (from the learning experiments)
- Chunks from structured fields (reuse `learn/03`), card name at the start of each chunk, Indian digit grouping (`Rs 1,00,000`).
- Embedding prefixes `search_document: ` / `search_query: `.
- Retrieval: top-k 4; drop hits < 0.55; drop hits > 0.12 below the best; max 2 chunks per card when unfiltered; filter by `cardIds` when known (explanations).
- FAQ handles definitions and single-card facts. Questions that start with or contain "which card", "best", "compare", "recommend", "vs" are answered with a canned reply pointing to the questionnaire (no LLM call).
- Known failure from the experiments to cover by tests: a model swapped lounge visits between two cards (2 ↔ 16). The entity-scoped grounding check must catch it.

## 4. Stages and gates
Do the stages in order. A stage is finished only when its **gate** passes. Rough time budgets assume the agent works continuously.

### S0 — Scaffold (~15 min)
- Root: `package.json` (private, scripts `dev:api`, `dev:web`, `test`, `lint`, `typecheck`, `build`), `pnpm-workspace.yaml` (`apps/*`, `packages/*`), `tsconfig.base.json`, README stub.
- `apps/api` (Fastify + TS + Vitest, `tsx watch`), `packages/shared` (Zod), `apps/web` (Next.js + Tailwind, static export), `services/ai` (extend the existing uv project: add fastapi, uvicorn[standard], pydantic-settings, httpx; dev: pytest, pytest-asyncio, ruff; package `src/cardwise_ai`).
- `.env.example` for api, ai, web. Use `IMPLEMENTATION.md` as the decision log (leave `docs/DECISIONS-LOG.md` as a pointer).
- **Gate:** `pnpm install` OK; `pnpm test` passes; `GET /health` works on api (8080) and ai (8000); `uv run pytest` passes; `pnpm --filter web build` produces `out/`.

### S1 — Node deterministic core (~45 min)
- Data loader (Zod) for `cards.seed.json` & `questionnaire.json` (`DATA_DIR` env; default `<repo>/data`).
- `catalog` (`CardRepository` + `JsonCardRepository`, `GET /v1/cards`, `/v1/cards/:id`).
- `questionnaire` (pure state machine per docs/04 §1: `askIf`, validation, `back`, dependent-answer dropping) and **deterministic parsers** ("40k", "₹40,000", "1 lakh", option labels, back/restart).
- `recommendation` (pure engine per docs/04 §2, constants in one file, reasons/caveats templates).
- `sessions` (`SessionStore` + `MemorySessionStore`, routes `POST /v1/sessions`, `POST /v1/sessions/:id/messages` (structured `answer`; free text → `clarify` for now), `POST /v1/sessions/:id/back`, `GET /v1/sessions/:id/recommendations`), `redirect`, error envelope, request IDs, CORS, helmet, rate limit, `/health`, `/ready`.
- **Gate:** golden test 10/10 against `data/personas.golden.json` (±1.0 score); scripted full-flow tests for two personas (9- and 10-question paths); a curl/PowerShell flow works with `AI_ENABLED=false`.

### S2 — Python AI service (~60 min)
Per docs/05 + this profile: config, token auth, `LLMProvider` + `OllamaProvider` + `FakeProvider` + wrappers, in-memory `VectorIndex` + keyword fallback + background rebuild, retriever, `checks/grounding.py` (number set + entity-scoped), prompts `EXTRACT_V1`/`FAQ_V1`/`EXPLAIN_V1`, endpoints `/health`, `/ready`, `/v1/extract`, `/v1/faq`, `/v1/explain/stream` (sentence-gated SSE), `/v1/search`.
- **Gate:** `uv run pytest` green (FakeProvider; includes grounding unit tests incl. the 2↔16 swap, SSE event-order tests, auth tests, keyword-fallback test). With real Ollama: manual `/v1/extract`, `/v1/faq`, `/v1/explain/stream` work; with Ollama stopped they fail fast (< timeouts) and `/ready` reports degraded.

### S3 — Integration (~40 min)
`ai-client` (HTTP + Fake + Disabled, breaker, timeouts, headers, Zod validation), Zod mirrors of the internal contract, **contract tests on `contracts/ai/*.json` on both sides**, chat orchestrator (structured answer → engine; text → deterministic parse → AI extract → clarify/faq/off_topic/back/restart; FAQ routing rule §3), SSE explanation relay with template fallback built from `reasons[]`, PII redaction, `/ready` showing `ai`/`llm`.
- **Gate:** scenarios 1–9 of docs/08 §2 pass (Vitest with `FakeAiClient`, pytest for the Python side); manual full flow with the real AI service + Ollama; manual flow with the AI service stopped; with `AI_ENABLED=false`.

### S4 — Web UI (~45 min)
Per `.github/instructions/web.instructions.md` and docs/01 §4–5.
- **Gate:** `pnpm --filter web build` → `out/`; manual full flow against local API in a browser, incl. Back, Start over, FAQ question, Apply click, streamed explanation, fallback with AI stopped, mobile width.

### S5 — Containers & Render config (~30 min)
Dockerfiles for `apps/api`, `services/ai`, `infra/render/ollama` (build context = repo root so `data/` is included; non-root; listen on `$PORT`); `infra/docker-compose.demo.yml` (api + ai; Ollama on the host via `host.docker.internal`); `render.yaml`; `scripts/smoke.ps1` (+ `.sh`); `docs/DEPLOY_RENDER.md` with click-by-click dashboard steps as an alternative to the Blueprint.
- **Gate:** if Docker Desktop is available: images build and the compose stack passes the smoke script. If not: a written self-review checklist in IMPLEMENTATION.md (the first deploy will be the real test).

### S6 — Deploy (human-in-the-loop, ~45+ min)
Order matters (deterministic product first):
1. Push the repo to GitHub.
2. Deploy `cardwise-api` (with `AI_ENABLED=false`) and `cardwise-web` (static). Smoke-test the public URL. **Demo-able at this point.**
3. Deploy `cardwise-ollama` (private + disk; wait for model pulls) and `cardwise-ai` (private). Set `AI_BASE_URL`, `INTERNAL_TOKEN` (same value in api and ai), flip `AI_ENABLED=true`. Check `/ready`, run smoke.
- **LLM plans:** *A* Ollama on Render (paid, CPU-only: expect seconds per sentence; start at 8 GB RAM for a 3B model). *B* Ollama on your laptop exposed with a tunnel (cloudflared/ngrok) and `OLLAMA_BASE_URL` pointing at it — laptop must stay on. *C* leave `AI_ENABLED=false` (full product, template explanations, no FAQ/free-text AI).
- Free web services sleep after ~15 min idle: open the app once before the demo, or use a paid plan.
- Check current Render docs for private-service hostnames, plan names and Blueprint syntax before finalising `render.yaml`.
- **Gate:** public smoke test green; `IMPLEMENTATION.md` §10 records URLs, env var names (no secrets), plan sizes and observed latencies.

### S7 — Polish & docs (~20 min)
README (setup in ≤ 10 commands), finish `IMPLEMENTATION.md` (all sections true), demo script, final acceptance run, `git tag v0.1-demo`.

## 5. Acceptance checklist (demo)
- [ ] Public web URL works on desktop and phone.
- [ ] Full flow, both paths (10 and 9 questions), `Back` works.
- [ ] Top-3 matches the reference for at least 3 personas.
- [ ] Free text: "I earn about 60k" works; gibberish → buttons again.
- [ ] FAQ "what is a fee waiver?" gives a sourced answer; "which card is best for fuel?" gives the canned pointer.
- [ ] AI explanation streams or falls back cleanly; no unverified numbers shown.
- [ ] AI service stopped → everything except FAQ/free-text AI still works; UI never shows a raw error.
- [ ] Apply button redirects; click logged.
- [ ] Sample-data banner + disclaimer visible; no secrets in repo; AI service not publicly reachable.

## 6. Demo script (3 minutes)
1. Open the URL, point at the sample-data banner. 2. Answer as an online shopper (Amazon/Flipkart, cashback, fee ≤ ₹500). 3. Show the top-3: ₹ estimate and "why". 4. Open the breakdown/caveats: "numbers come from our engine, not the LLM". 5. Ask "what is a fee waiver?" (RAG with sources). 6. Ask "which card is best for fuel?" (canned pointer — deliberate guardrail). 7. Click Apply. 8. Mention the architecture: deterministic core, grounded LLM edge, works with AI off.

## 7. Cut list → production path
Postgres/pgvector (docs/03 §4), Drizzle migrations and roles, ingestion CLI, CI (docs/06 §5), mypy, Playwright, retention job, rate limiting in a shared store, multi-instance sessions, admin portal, React Native, AWS (docs/06 §7).

## 8. Risks tonight
| Risk | Mitigation |
|---|---|
| Ollama on Render slow/OOM/unaffordable | Plans B/C; deploy deterministic product first |
| Docker build errors found only at deploy | S5 gate; build locally if Docker is available; read Render build logs and paste them to the agent |
| CORS / private-networking mistakes | `CORS_ORIGINS` exact origin; `AI_BASE_URL` from Render's private hostname; `/ready` shows `ai` status |
| Small model mis-extracts JSON | deterministic parsers first; low confidence → buttons |
| Agent runs out of steam mid-way | each stage has a gate and a "continue" prompt (`PROMPTS.md`) |
