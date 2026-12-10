---
applyTo: "services/ai/**"
---
# Python AI service rules
- Python 3.13 (match the developer machine), uv project already initialised in `services/ai` (extend `pyproject.toml`; keep `learn/`). Package `src/cardwise_ai`. Lint with ruff; tests with pytest + pytest-asyncio + httpx `AsyncClient`.
- FastAPI + Pydantic v2, fully async, config via pydantic-settings (fail fast). Every route except `/health` requires `X-Internal-Token` (constant-time compare). Listen on `0.0.0.0:$PORT` (default 8000).
- Only `llm/ollama_provider.py` imports `ollama`. `LLMProvider` protocol: `chat`, `chat_stream`, `embed`, `health`. Add `FakeProvider` for tests. Wrap with semaphore (`LLM_MAX_CONCURRENCY`, default 1), `asyncio.timeout`, circuit breaker.
- Embeddings: `nomic-embed-text` needs prefixes `search_document: ` (chunks) and `search_query: ` (queries), added inside the provider.
- RAG (demo profile): build chunks from structured fields (reuse `learn/03` logic), embed in batches of 16 at startup in the background, hold in an in-memory `VectorIndex`. Until embeddings are ready, or if Ollama is down, use a keyword index (token overlap) so `/v1/faq` still degrades gracefully; retry embedding every 30 s.
- Retrieval: top-k 4, absolute cutoff `RAG_MIN_SIM=0.55` AND relative cutoff (drop hits > 0.12 below best), max 2 chunks per card when no `cardIds` filter; filter by `cardIds` when given.
- Structured output: Pydantic model → `format=Model.model_json_schema()`, temperature 0, validate, one stricter retry, then low-confidence failure result. `value` must be ⊆ allowed values.
- `/v1/explain/stream`: SSE, sentence-gated (verify each sentence with `checks/grounding.py` before emitting), always end with `done` or `fallback`. Grounding = number-set membership **plus** entity-scoped check (numbers in a sentence naming a card must appear in that card's facts/chunks). Forbid "lakh/crore/k" amounts.
- Prompts are versioned constants in `llm/prompts/`. User text only in the `user` role, ≤ 500 chars. Logs: lengths/latency/intent only, never raw text.
- Tests use `FakeProvider`. A `@pytest.mark.live` suite (skipped by default) ports the cases from `learn/03b_rag_eval.py` for real-Ollama checks.
