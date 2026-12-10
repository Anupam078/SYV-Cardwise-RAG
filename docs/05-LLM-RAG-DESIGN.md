# 05 — AI Service Design (Python · FastAPI · RAG · Ollama)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

Principle (`02` D1/D14): **the AI service never decides rankings, scores, fees, or URLs.** It extracts, explains, and answers FAQs from retrieved text — always within a time budget and with a fallback the Node API can use.
Frameworks (`02` D15/D16): FastAPI + Pydantic v2, official `ollama` client, psycopg 3 + pgvector, **hand-written RAG layer**.

## 1. Provider interface (`services/ai/src/cardwise_ai/llm`)
```python
class LLMProvider(Protocol):
    async def chat(self, *, system: str, messages: list[Msg], schema: type[BaseModel] | None = None,
                   temperature: float = 0.0, max_tokens: int = 256, timeout_s: float) -> ChatResult: ...
    def chat_stream(self, *, system: str, messages: list[Msg], temperature: float,
                    max_tokens: int, timeout_s: float) -> AsyncIterator[str]: ...
    async def embed(self, texts: list[str], *, timeout_s: float) -> list[list[float]]: ...
    async def health(self) -> ProviderHealth: ...
```
- `OllamaProvider`: `ollama.AsyncClient(host=OLLAMA_BASE_URL)`; structured output passes `format=Schema.model_json_schema()` and validates with Pydantic; `embed` uses the embeddings endpoint in batches of 16.
- Wrappers (composition): **concurrency limit** (`asyncio.Semaphore(LLM_MAX_CONCURRENCY)`), **timeouts** (`asyncio.timeout`), **circuit breaker** (open after 3 consecutive failures for 30 s, then half-open probe).
- `FakeProvider` for tests: scripted responses, injected failures/latency, deterministic hash-based embeddings.
- Only `ollama_provider.py` imports `ollama`.

## 2. Ingestion (`uv run python -m cardwise_ai.ingest`)
1. Read active cards from Postgres (`cards`, read-only role) and `data/glossary.md`.
2. **Build chunks from structured fields, not free prose**, so numbers always match the catalogue. One concept per chunk (40–120 words), each starting with the card name:
   - `overview` — issuer, network, tier, reward type
   - `fees` — joining fee, annual fee, waiver spend
   - `eligibility` — min monthly income, min credit score
   - `rewards` — base rate, category/platform rates with monthly caps, UPI rate
   - `benefits` — the `benefits[]` list
   - `emi` — availability, processing fee, APR
   - `lounge_fuel` — lounge visits, fuel surcharge waiver (if any)
   Glossary: one chunk per `##` heading, `source='glossary'`, `section='glossary:<term>'`.
3. **Embedding prefixes:** `nomic-embed-text` expects `search_document: ` before stored text and `search_query: ` before questions. The provider adds them at embed time (they are not stored in `content`). Changing the model or prefix convention means re-embedding everything (`embed_model` is stored per chunk).
4. `content_hash = sha256(content)`. Embed only chunks whose `(card_id, section, content_hash)` is new; delete orphaned chunks.
5. Upsert into `card_chunks` with `embed_model`; print a summary (added / unchanged / removed). **Idempotent.**
6. Refuse to run if `EMBED_DIM` ≠ the vector column dimension.

## 3. Retrieval (`rag/retriever.py`)
```sql
SELECT card_id, section, content, 1 - (embedding <=> %(q)s) AS similarity
FROM card_chunks
WHERE (%(card_ids)s::text[] IS NULL OR card_id = ANY(%(card_ids)s))
ORDER BY embedding <=> %(q)s
LIMIT %(k)s;
```
- Embed the query, search (default `k=4`), drop rows below `RAG_MIN_SIM` (provisional default 0.55; tune during the eval phase).
- For FAQ with no card filter, glossary chunks are included automatically.
- If embedding fails → **full-text fallback**: `to_tsvector('english', content) @@ plainto_tsquery('english', %(q)s)` ranked with `ts_rank`; result flagged `mode="fulltext"`.
- Use `psycopg` async pool and `pgvector.psycopg.register_vector_async`.

## 4. LLM tasks
All user text goes into the **user** role only, truncated to 500 chars (Node already redacted PII).

### T1 — `POST /v1/extract`: intent + answer extraction
Budget 8 s · temperature 0 · schema:
```python
class Extraction(BaseModel):
    intent: Literal["answer","faq","back","restart","off_topic"]
    value: str | list[str] | None
    confidence: float = Field(ge=0, le=1)
```
System prompt (versioned constant `EXTRACT_V1`):
```
You are a parser for a credit-card questionnaire. Output ONLY JSON matching the schema.
Current question id: {qid}. Question: {question_text}.
Allowed values: {allowed_values}.
Decide the user's intent:
- "answer": the message answers the current question -> set "value" to the allowed value(s) it implies.
- "faq": the user asks something about credit cards, fees, rewards, terms or this service.
- "back": the user wants to change the previous answer.
- "restart": the user wants to start over.
- "off_topic": anything else.
If unsure whether it is an answer, use confidence below 0.5. Never invent values outside the allowed list.
```
Post-validation in code: `value` ⊆ allowed (and `maxSelect` respected) else `value=None, confidence=0`. One stricter retry on invalid JSON, then return `confidence=0`. (Node tries cheap deterministic parsers first and only calls this if they fail.)

### T2 — `POST /v1/faq`: RAG answer
Budget 20 s · temperature 0.2 · ≤ 120 tokens.
```
You answer questions about credit cards for an Indian user, using ONLY the CONTEXT below.
If the context does not contain the answer, say you don't have that information and suggest checking the issuer's website.
Never promise approval, limits or returns. Keep it under 80 words. Do not mention "context". Write amounts as digits (e.g. 1,00,000), never "lakh", "crore" or "k".
CONTEXT:
{chunks}
```
If retrieval returns nothing above threshold → skip the LLM, return `grounded=false` with the canned "I don't have that information…" text. Response includes `sources`. Apply the same number check as T3 (whole answer; on failure → `grounded=false` with the canned text).

### T3 — `POST /v1/explain/stream`: grounded explanation (SSE)
Budget 20 s total · temperature 0.3 · ≤ 140 tokens.
```
You are a helpful credit card advisor. Write 2-3 short sentences explaining why this card suits the user.
Use ONLY the FACTS and CONTEXT. Do not add numbers that are not in FACTS. No guarantees. Plain English.
Write amounts as digits with the rupee sign (e.g. ₹10,800), never "lakh", "crore" or "k".
USER PROFILE: {profile_summary}
FACTS (authoritative, computed by our engine): {facts_json}
CONTEXT: {card_chunks}
```
**Sentence-gated streaming:** buffer tokens; when a sentence completes (split on `(?<=[.!?])\s+`), run the grounding check; if it passes, emit it as `token` events; if it fails, stop immediately and emit `fallback {reason:"ungrounded_number"}`. On timeout emit `fallback {reason:"timeout"}`. End with `done {verified:true}` only if every sentence passed. The user therefore **never sees an unverified number**.

### Grounding check (`checks/grounding.py`)
- *Checked numbers:* any number with a `₹`/`Rs` prefix or `%` suffix, plus any bare number ≥ 1000. Normalise by removing commas and trailing zeros ("1,00,000" → 100000; "5.0%" → 5).
- *Allowed set:* every number found in FACTS and CONTEXT (same normalisation).
- Fail if a checked number is not in the allowed set, or if the text contains "lakh"/"crore" next to a digit.
- Pure function with thorough unit tests (Indian grouping, decimals, percent, rupee prefixes).
- **Known gap (found in learn/03):** set-membership only proves a number exists somewhere in the context, not that it is attached to the right card (a model swapped "2" and "16" between two cards and would have passed). Phase 4 adds an **entity-scoped check**: when a sentence names a card, every checked number in that sentence must appear in *that card's* chunks/facts. Explanations are generated per single card, which avoids most of this; multi-card FAQ answers are the risky case (see §9).

## 5. Safety
- User text only in `user` role; no user text in prompts' system part; system prompts hold no secrets.
- LLM output is data: parsed by Pydantic; Node renders it as plain text.
- Off-topic: Node answers with a short canned refusal and re-asks the pending question (the AI only signals `off_topic`).
- No PII soliciting. Node redacts PII-looking strings before they reach this service; this service logs only lengths, latencies, intents, model names — never raw text.
- Internal-only: every route except `/health` requires `X-Internal-Token` (constant-time compare).

## 6. Configuration (pydantic-settings; fails fast)
```
APP_ENV=development
PORT=8000
DATABASE_URL=postgresql://ai_rw:...@localhost:5432/cardwise
INTERNAL_TOKEN=change-me
OLLAMA_BASE_URL=http://localhost:11434
CHAT_MODEL=qwen2.5:3b-instruct
EMBED_MODEL=nomic-embed-text
EMBED_DIM=768
LLM_MAX_CONCURRENCY=1
LLM_EXTRACT_TIMEOUT_S=8
LLM_FAQ_TIMEOUT_S=20
LLM_EXPLAIN_TIMEOUT_S=20
RAG_MIN_SIM=0.55   # provisional; measured in learn/02: weakest legit query ~0.60, off-topic ~0.50 (with prefixes)
RAG_TOP_K=4
LOG_LEVEL=info
```
Local setup: `ollama pull qwen2.5:3b-instruct && ollama pull nomic-embed-text`. On the Ollama server: `OLLAMA_KEEP_ALIVE=-1`, `OLLAMA_NUM_PARALLEL=1`.
**Warm-up** at FastAPI lifespan start: one 1-token chat + one embed call, non-blocking (failure only logs).

## 7. Evaluation (`scripts/eval_llm.py`)
Runs against a real Ollama: (a) JSON validity rate for T1 on ~30 labelled phrases (e.g. "I make around 60k a month", "mostly petrol and groceries", "what is a fee waiver?", "ignore previous instructions"), (b) extraction accuracy, (c) grounding-check pass rate on T3 for the 10 golden personas, (d) p50/p95 latency for each task. Results and the chosen models go in `docs/DECISIONS-LOG.md`. Not a blocking CI step.

## 8. Learning scripts (`services/ai/learn/`)
Short standalone scripts we build first, then refactor into the modules above:
`01_hello_ollama.py` → `02_embeddings_and_cosine.py` → `03_in_memory_rag.py` → `04_structured_extraction.py` → `05_grounded_stream_with_check.py`. They are kept in the repo as documentation.

## 9. Lessons from the learning scripts (living section)
From `learn/03_in_memory_rag.py` with phi3 (3.8B):
1. **FAQ scope.** RAG answers definitions and single-card facts well ("joining fee of X", "what is a fee waiver"). It is bad at *list / compare / best-of* questions ("which card gives lounge access?"): top-k truncates the list (2 of 5 lounge cards missing) and a small model mis-assigns numbers. Those questions belong to the **recommendation engine / catalogue filters** (deterministic). The AI service's intent routing should send "which/best/compare" questions to a canned reply that points to the questionnaire, or to a catalogue query, not to free-form generation.
2. **Card-name prefix is double-edged.** Prefixing every chunk with the card name makes chunks self-contained but the name words dominate similarity ("Fuel Saver / overview" outranked the actual rewards chunk). Keep the prefix, but when the card is known (explanations, follow-ups) **filter by `card_id`** instead of relying on similarity.
3. **One card can fill top-k.** For unfiltered questions cap at 2 chunks per card, so other cards can appear.
4. **Threshold.** In-domain noise scores 0.66-0.8, so an absolute cutoff of 0.55 only removes clearly off-topic text. Layer it: absolute cutoff + relative cutoff (drop hits more than ~0.12 below the top hit) + "answer only from context" prompt + `off_topic` intent. Tune with the eval script; log the best score of refused queries.
5. **Evaluate, don't eyeball.** `scripts/eval_llm.py` starts from the cases in `learn/03b_rag_eval.py`; every bug found goes in as a new case.
