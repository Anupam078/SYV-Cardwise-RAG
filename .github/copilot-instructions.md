# CardWise — instructions for the coding agent (always on)

**Deadline build:** a deployed demo must exist this evening. `docs/09-DEMO-PROFILE.md` is the authoritative scope and stage plan. Where docs 01–08 conflict with it, **09 wins**. Docs 01–08 describe the production target; keep the seams so it can be restored later.

## What we are building
CardWise: a chatbot that asks 9–10 questions, then recommends the top-3 credit cards with ₹ estimates, a grounded AI explanation, FAQ answers (RAG) and an Apply redirect. All card data is fictional sample data (`data/cards.seed.json`) and must be shown with a visible "sample data" banner.

## Architecture (demo profile)
Browser (Next.js static export) → **Node API** (Fastify, public) → **Python AI service** (FastAPI, private) → **Ollama**.
No database tonight: JSON catalogue, in-memory sessions (`SessionStore` interface), in-memory vector index in the AI service (`VectorIndex` interface). Contracts: `docs/03-ARCHITECTURE.md` §5; examples in `contracts/ai/*.json`.

## Non-negotiable principles
1. **Deterministic core, LLM at the edges.** Questions, eligibility, scoring, ranking, ₹ numbers, fees and redirect URLs are plain code in Node (`docs/04`). The LLM only extracts answers from free text, explains results, and answers FAQs from retrieved text. It never changes a ranking, number or URL.
2. **The product must fully work with the AI service and Ollama off** (`AI_ENABLED=false` must give a complete flow). Every AI call has a timeout, a circuit breaker (Node side) and a deterministic fallback.
3. Only the Node API is public. The browser never calls the AI service. Only the AI service talks to Ollama.
4. **Grounding:** explanations/FAQ may only repeat numbers present in the supplied FACTS/CONTEXT, and a number in a sentence naming a card must belong to *that* card. Check sentence-by-sentence before streaming; on failure emit `fallback`.
5. FAQ scope: definitions and single-card facts. "Which / best / compare" questions are NOT answered by the LLM — reply with a canned pointer to the questionnaire (see `docs/05` §9).
6. No secrets in git. No raw user text in logs. Redact PII-like strings before storing/forwarding.

## Layout
`apps/api` (Node, TypeScript strict, Fastify 5, Zod, Vitest) · `apps/web` (Next.js App Router, Tailwind, `output: 'export'`) · `packages/shared` (Zod schemas) · `services/ai` (Python 3.13, uv, FastAPI, Pydantic v2, ollama client, pytest, ruff; **already contains `learn/` scripts and a `pyproject.toml` — extend, don't recreate**) · `data/` · `contracts/ai/` · `infra/` · `docs/` · `IMPLEMENTATION.md`.
Reuse `services/ai/learn/03_in_memory_rag.py` (`inr`, `card_chunks`, `glossary_chunks`, retrieval) as the basis of the production chunker/retriever.

## How to work
- Work **stage by stage** (`docs/09` §4). Each stage ends with its *gate* (tests/commands that must pass). Run the gate yourself; if it fails, fix before moving on. Stop and report at the end of the stages requested in the prompt.
- **Maintain `IMPLEMENTATION.md` as you go (mandatory).** After every stage: append a journal entry (goal, what was built, files, commands run, problems and fixes, test results, gate result); add every non-trivial decision to the Decision Log with reason and alternatives; keep the Architecture, Flow, API and Run sections true. Write for a reader who is new to RAG: plain English first, jargon explained.
- Don't ask questions unless truly blocked. Pick the simplest option that satisfies the docs and record it in the Decision Log.
- Write tests with the code. Node: `pnpm test`, `pnpm lint`, `pnpm typecheck`. Python (in `services/ai`): `uv run pytest`, `uv run ruff check .`.
- **The user is on Windows (PowerShell).** Commands, npm scripts and docs must work in PowerShell: no bash-only syntax (`export`, `rm -rf`, `&&` chains in docs for PowerShell 5, inline env vars). Use `cross-env` or code defaults where env vars are needed in scripts. Use forward slashes in code paths.
- Pin dependency versions and commit lockfiles (`pnpm-lock.yaml`, `uv.lock`). Check current official docs for library APIs (Fastify 5, Next.js, FastAPI, ollama-python, Render) instead of relying on memory. Add a dependency only if needed; record why.
- Never invent real-world card facts. Never call an external LLM API; Ollama only (provider interface allows others later).
- Listen on `0.0.0.0` and `process.env.PORT` / `PORT` env in every service (Render requirement).
