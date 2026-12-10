# Prompts for VS Code GitHub Copilot (Agent mode)

**Status:** Prompt 1 (S0 + S1) ✅ done. Next: **Prompt 2**.
**Conventions learned so far:** run Node commands as `corepack pnpm ...` (decision D-018); run Python commands from `services/ai` with `uv run ...`; PowerShell only.
Paste prompts one at a time and read the gate result each time. If Copilot stops midway use CONTINUE; if it loops on a failure use FIX.

---
## PROMPT 1 — Kickoff + S0 + S1  ✅ DONE (kept for reference)
(See git history; scaffold, deterministic Node core, 23 tests, golden 10/10.)

---
## PROMPT 2 — S2 (Python AI service)  ← PASTE THIS NEXT
```
Continue CardWise. S0 and S1 are done. First a correction: I have now added services/ai/learn/ (01_hello_ollama.py, 02_embeddings_and_cosine.py, 03_in_memory_rag.py, 03b_rag_eval.py, README.md). They are teaching scripts: read them, reuse their logic, but do not refactor or delete them. Add a short correction note to the S0 journal entry in IMPLEMENTATION.md (the learn scripts were missing from the repo and were added afterwards; S2 is based on them).

Then read: IMPLEMENTATION.md, docs/09 sections 3 and 4 (S2), docs/05 (all, including section 9 lessons), docs/03 sections 5.2 and 6, contracts/ai/*.json, .github/instructions/python-ai.instructions.md, and apps/api/src/config/env.ts (to stay consistent with the Node side: AI_BASE_URL, INTERNAL_TOKEN).

Implement Stage S2 fully, including its gate, in services/ai. Extend the existing uv project (keep Python 3.13; add `ollama` and anything else you need with `uv add`; keep ruff and pytest). Work in this order and run the tests after each step:
1. Config (pydantic-settings: PORT default 8000, INTERNAL_TOKEN, OLLAMA_BASE_URL, CHAT_MODEL default qwen2.5:3b-instruct, EMBED_MODEL default nomic-embed-text, LLM_* timeouts, LLM_MAX_CONCURRENCY=1, RAG_MIN_SIM=0.55, RAG_REL_CUTOFF=0.12, RAG_TOP_K=4, DATA_DIR default <repo>/data), JSON logging with request_id (never raw user text), token auth dependency on every route except /health.
2. llm/: LLMProvider protocol (chat, chat_stream, embed, health), OllamaProvider (ollama.AsyncClient; add the nomic prefixes "search_document: " / "search_query: " INSIDE the provider; structured output via format=Model.model_json_schema()), FakeProvider (scriptable responses/failures/latency, deterministic hash-based embeddings), and wrappers: semaphore, asyncio timeout, circuit breaker (3 failures -> open 30 s).
3. rag/: Pydantic models for the card JSON; chunker ported from learn/03 (inr, card_chunks, glossary_chunks); VectorIndex protocol with InMemoryVectorIndex and KeywordIndex (token overlap); a background index builder that embeds in batches of 16 at startup WITHOUT blocking startup, retries every 30 s if Ollama is down, and drives /ready state (building | keyword_only | ready); retriever with absolute cutoff, relative cutoff, max 2 chunks per card when no cardIds filter, and cardIds filtering.
4. checks/grounding.py: number-set membership AND entity-scoped check (numbers in a sentence that names a card must appear in that card's facts/chunks); normalise Indian grouping and trailing zeros (4.0% == 4%); reject "lakh/crore/k" amounts. Unit tests must include the real failure from the experiments: "Zenith Infinite and Orbit Fashion Rewards offer 2 and 16 visits respectively" must FAIL against the true data (Zenith Infinite 16, Orbit Fashion Rewards 2).
5. prompts/: EXTRACT_V1, FAQ_V1, EXPLAIN_V1 exactly as in docs/05.
6. Endpoints with request/response models that match contracts/ai/*.json: GET /health, GET /ready, POST /v1/extract (validate value is a subset of the allowed values and maxSelect; one stricter retry; then confidence 0), POST /v1/faq (no hit above the cutoffs -> canned "I don't have that information" without calling the LLM; otherwise LLM answer, grounding check, sources), POST /v1/explain/stream (SSE, sentence-gated: verify each sentence before emitting it; always end with done or fallback), POST /v1/search.
7. Tests (pytest, FakeProvider only): grounding, chunker (numbers match the seed data), retriever cutoffs, keyword fallback when embeddings are unavailable, SSE event order incl. fallback on a bad number, auth (missing/wrong token), /ready states, and CONTRACT tests that parse every contracts/ai/*.json with your Pydantic models. Add a pytest.mark.live suite (skipped by default) porting the CASES from learn/03b_rag_eval.py to the real endpoints.

Gate: `uv run pytest` and `uv run ruff check .` pass; the service starts in under 3 seconds even when Ollama is stopped; with Ollama running I can call /v1/extract, /v1/faq and /v1/explain/stream (give me working PowerShell commands, using Invoke-RestMethod for JSON and curl.exe -N for the SSE stream); with Ollama stopped those calls fail fast (within their timeouts) and /ready reports degraded.

Mandatory: update IMPLEMENTATION.md (S2 journal, new decisions D-026 onward with reasons and alternatives, sections 6, 7 and 9, status icons). Do not start S3. Finish with: what works, my verification commands, deviations from the docs, and the most likely next problem.
```

---
## PROMPT 3 — S3 (Integration)
```
Continue CardWise. Read IMPLEMENTATION.md, docs/09 (S3), docs/03 sections 5-6, docs/08 section 2. Implement Stage S3 fully with its gate: the Node ai-client (HttpAiClient, FakeAiClient, DisabledAiClient for AI_ENABLED=false) with circuit breaker, timeouts, X-Internal-Token / X-Request-Id / X-Contract-Version headers and Zod validation; Zod mirrors of the internal contract in packages/shared; contract tests on contracts/ai/*.json on the Node side (the Python side already has them); extend the shared TurnSchema with faq_answer and off_topic as in docs/03 section 5.1; the chat orchestrator (structured answer -> engine; text -> deterministic parser -> AI extract -> clarify/faq/off_topic/back/restart; the routing rule that sends which/best/compare/recommend questions to a canned reply pointing to the questionnaire without any LLM call); the SSE explanation relay GET /v1/sessions/:id/recommendations/:cardId/explanation with a template fallback built from the engine's reasons; PII redaction before storing or forwarding text; /ready showing ai and llm status. Add Vitest tests for scenarios 1-9 of docs/08 section 2 using FakeAiClient. Give me PowerShell commands to run the whole stack locally with the real AI service and Ollama, and to test with the AI service stopped. Update IMPLEMENTATION.md. Do not start S4.
```

## PROMPT 4 — S4 (Web UI)
```
Continue CardWise. Read IMPLEMENTATION.md, docs/09 (S4), docs/01 sections 4-5, .github/instructions/web.instructions.md and docs/03 section 5.1. The current apps/web is only a landing page. Implement Stage S4 with its gate: the Next.js static-export chat UI in apps/web talking only to the Node API (NEXT_PUBLIC_API_BASE_URL), with all states in the web instructions (quick-reply chips, multi-select with confirm, progress, typing indicator, Back, Start over, FAQ answers with sources, result cards with "estimate" wording and breakdown/caveats, closest matches, streamed explanation with silent template fallback, sample-data banner, disclaimer, error/retry, silent new session on 404, mobile layout). Make it polished and trustworthy (clean typography, clear hierarchy, accessible contrast). Update IMPLEMENTATION.md. Give me PowerShell commands to run it against the local API.
```

## PROMPT 5 — S5 (containers, Render config, README)
```
Continue CardWise. Read IMPLEMENTATION.md and docs/09 (S5, S6, S7) and docs/06. Check Render's CURRENT documentation for Blueprint syntax, private-service networking, static sites and plan names before writing any config, and tell me anything in the docs that is outdated. Implement Stage S5: Dockerfiles for apps/api, services/ai and infra/render/ollama (build context = repo root, data/ included, non-root, listen on 0.0.0.0:$PORT), infra/docker-compose.demo.yml, render.yaml, scripts/smoke.ps1 and smoke.sh, and docs/DEPLOY_RENDER.md with click-by-click dashboard steps (as an alternative to the Blueprint), env var tables (names only), the deploy ORDER from docs/09 S6 (api + static web first with AI_ENABLED=false, then ollama + ai), and plans A/B/C. If Docker is available build and test; if not, do a careful self-review and record it. Also write the README and complete every section of IMPLEMENTATION.md. Do not deploy anything yourself; give me exact steps.
```

## PROMPT 6 — Deploy help (paste while deploying)
```
We are on Stage S6 of CardWise. Where I am: <what you did / which service>. Error or log output: <paste>. Diagnose using docs/09 and docs/DEPLOY_RENDER.md, give me the smallest fix and exactly which setting or file to change, then update IMPLEMENTATION.md section 10 with the problem and the fix.
```

## CONTINUE
```
Continue where you stopped. First open IMPLEMENTATION.md and check git status to see what is done, then finish the current stage and its gate, update IMPLEMENTATION.md, and report. Do not start the next stage.
```

## FIX
```
Stop changing things. Re-read the failing test or command output carefully, state the root cause in two sentences, then make the smallest change that fixes it and re-run the gate. Record the problem and fix in IMPLEMENTATION.md.
```
