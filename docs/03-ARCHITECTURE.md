# 03 — Architecture (hybrid: Node.js product API + Python AI service)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

## 1. System context
```mermaid
flowchart LR
  U[Browser / later React Native] -->|HTTPS REST + SSE| API[Node.js API - Fastify - PUBLIC]
  WEB[Next.js web - UI only] --> API
  API --> PG[(PostgreSQL + pgvector)]
  API -->|internal REST/SSE + token| AI[Python AI service - FastAPI - PRIVATE]
  AI --> PG
  AI -->|LLMProvider| OL[Ollama - chat + embeddings]
  API -->|302 + click log| ISS[Issuer / partner site]
```
**Rules:** only the Node API is public. The browser never calls the AI service. Only the AI service talks to Ollama. If the AI service is unreachable, the Node API degrades gracefully (§6).

## 2. Chat turn (sequence)
```mermaid
sequenceDiagram
  participant C as Client
  participant A as Node API
  participant Q as Questionnaire (pure TS)
  participant S as AI service (Python)
  participant V as pgvector
  participant L as Ollama
  C->>A: POST /v1/sessions/:id/messages {answer | text}
  A->>A: redact PII, truncate, load state
  alt structured answer
    A->>Q: validate -> next question
  else free text
    A->>A: deterministic parser (labels, "40k", back/restart)
    alt parser failed
      A->>S: POST /v1/extract (timeout 10s, breaker)
      S->>L: chat (JSON schema, temp 0)
      L-->>S: JSON
      S-->>A: {intent, value, confidence} (validated)
      Note over A: failure/low confidence -> clarify with buttons
    end
  end
  alt intent = faq
    A->>S: POST /v1/faq
    S->>L: embed(query)
    S->>V: top-k chunks
    S->>L: chat grounded on chunks
    S-->>A: {answer, sources}
  end
  alt questionnaire complete
    A->>A: recommend() deterministic -> store
    A-->>C: complete
    C->>A: GET /recommendations (instant)
    C->>A: GET /recommendations/:cardId/explanation (SSE)
    A->>S: POST /v1/explain/stream {facts from engine}
    S->>V: chunks filtered by card_id
    S->>L: chat stream; verify numbers sentence-by-sentence
    S-->>A: SSE token/done/fallback
    A-->>C: relay SSE
  end
```

## 3. Repository layout
```
cardwise/
├── AGENTS.md  ·  .agents/rules/*.md  ·  docs/  ·  data/  ·  contracts/ai/*.json
├── apps/
│   ├── api/                         # Node.js (TypeScript, Fastify)
│   │   ├── src/
│   │   │   ├── server.ts, app.ts, config/env.ts
│   │   │   ├── db/ (schema.ts, client.ts, migrations/)
│   │   │   ├── modules/
│   │   │   │   ├── catalog/         # cards repository + routes
│   │   │   │   ├── questionnaire/   # PURE state machine + loader + deterministic parsers
│   │   │   │   ├── recommendation/  # PURE engine
│   │   │   │   ├── sessions/        # service + routes
│   │   │   │   ├── chat/            # orchestrator: parse -> ai-client -> fallbacks
│   │   │   │   ├── ai-client/       # AiClient interface, HttpAiClient, FakeAiClient, breaker
│   │   │   │   └── redirect/
│   │   │   ├── plugins/ (cors, helmet, rate-limit, request-id)
│   │   │   └── scripts/ (seed.ts)
│   │   ├── test/
│   │   └── Dockerfile
│   └── web/                         # Next.js UI (vibe-coded)
├── services/
│   └── ai/                          # Python (uv project)
│       ├── pyproject.toml, uv.lock, .python-version, Dockerfile
│       ├── learn/                   # step-by-step learning scripts (01_hello_ollama.py ...)
│       ├── src/cardwise_ai/
│       │   ├── main.py              # FastAPI app factory, lifespan (pool, warm-up)
│       │   ├── config.py            # pydantic-settings
│       │   ├── schemas.py           # Pydantic request/response models
│       │   ├── api/ (health.py, extract.py, faq.py, explain.py, search.py, auth.py)
│       │   ├── llm/ (provider.py, ollama_provider.py, fake.py, breaker.py, prompts/)
│       │   ├── rag/ (chunker.py, ingest.py, retriever.py, db.py)
│       │   ├── checks/ (grounding.py)
│       │   └── logging.py
│       ├── scripts/ (eval_llm.py)
│       └── tests/
├── packages/shared/                 # Zod schemas (public API + internal AI contract mirror)
├── infra/ (docker-compose.yml, render/, aws/)
├── .github/workflows/ci.yml
├── pnpm-workspace.yaml, package.json
```
Dependency rules: Node `recommendation/` and `questionnaire/` are **pure** (no DB, no network, no LLM). Node `chat/` is the only module that combines them with `ai-client/`. In Python, only `llm/ollama_provider.py` imports `ollama`; `api/` routes are thin and call `rag/` and `llm/` through dependencies.

## 4. Data model (PostgreSQL) — owned by Drizzle (Node)
```sql
cards(
  id text primary key, name text not null, issuer text not null, network text not null, tier text not null,
  joining_fee int not null, annual_fee int not null, annual_waiver_spend int,
  min_monthly_income int not null, min_credit_score int not null,
  reward_type text not null, base_rate_pct numeric not null,
  rewards jsonb not null, features jsonb not null,
  benefits text[] not null, cashback_highlights text[] not null,
  apply_url text not null, is_sample boolean not null default true,
  active boolean not null default true, last_verified date not null,
  created_at timestamptz default now(), updated_at timestamptz default now()
)
-- RAG chunks: schema by Drizzle, CONTENT owned by the Python AI service
card_chunks(
  id uuid primary key default gen_random_uuid(),
  card_id text references cards(id) on delete cascade,   -- null for glossary chunks
  source text not null,            -- 'card' | 'glossary'
  section text not null,           -- overview|fees|eligibility|rewards|benefits|emi|lounge_fuel|glossary:<term>
  content text not null,
  content_hash text not null,
  embedding vector(768) not null,  -- dimension = EMBED_DIM
  embed_model text not null,
  created_at timestamptz default now(),
  unique(card_id, section, content_hash)
)
create index on card_chunks using hnsw (embedding vector_cosine_ops);
create index on card_chunks(card_id);
create index on card_chunks using gin (to_tsvector('english', content));   -- full-text fallback

sessions(id uuid pk default gen_random_uuid(), status text not null, questionnaire_version int not null,
  answers jsonb not null default '{}', current_question_id text, created_at, updated_at)
messages(id bigserial pk, session_id uuid fk, role text, content text, meta jsonb, created_at)
recommendations(id uuid pk, session_id uuid fk, engine_version text, profile jsonb, results jsonb, created_at)
click_events(id bigserial pk, session_id uuid, card_id text fk, created_at)
```
**DB roles:** `api_rw` (Node: everything) and `ai_rw` (Python: SELECT on `cards`; SELECT/INSERT/UPDATE/DELETE on `card_chunks`). Retention: sessions/messages older than 30 days purged by a script.

## 5. APIs
### 5.1 Public API (Node) — base `/v1`, JSON, schemas in `packages/shared`
Error envelope: `{ "error": { "code", "message", "requestId" } }`.
| Method & path | Purpose | Notes |
|---|---|---|
| `POST /sessions` | Create session | `{ sessionId, botMessage, question, progress }` |
| `POST /sessions/:id/messages` | Send answer or text | Body `{ answer?: {questionId, value}, text?: string }` (exactly one) → **Turn** |
| `POST /sessions/:id/back` | Undo last answer | Turn |
| `GET /sessions/:id/recommendations` | Deterministic top-3 | Instant; 409 if incomplete |
| `GET /sessions/:id/recommendations/:cardId/explanation` | **SSE** narrative | Relayed from AI service; events `token`, `done`, `fallback`; always ends with `done` or `fallback` |
| `GET /cards`, `GET /cards/:id` | Catalogue | cached headers |
| `GET /redirect/:cardId?sessionId=` | Click log + 302 | host allow-list from active cards |
| `GET /health` · `GET /ready` | Liveness · readiness | `/ready` → `{db, ai: "ok"\|"degraded", llm: "ok"\|"degraded"}`; 503 **only** if DB down |

**Turn** (discriminated on `type`): `question | clarify | faq_answer | complete | off_topic`; each carries `botMessage` and, where relevant, `question` (id, text, type, options, maxSelect) and `progress {current,total}`; `faq_answer` carries `answer` and `sources[]`.
**RecommendationDTO:** `{ cardId, name, issuer, network, rank, score, fees:{joining,annual,effectiveAnnual}, estimatedAnnualBenefitRs, estimatedNetAnnualValueRs, breakdown:[{label,amountRs}], reasons[], caveats[], cashbackHighlights[], confidence, applyUrl, isSample }`; envelope adds `{ engineVersion, disclaimer, closestMatches }`.

### 5.2 Internal AI API (Python, FastAPI) — base `http://ai:8000`, **private**
Headers on every call: `X-Internal-Token` (shared secret), `X-Request-Id`, `X-Contract-Version: 1`. Models are Pydantic in `schemas.py`; OpenAPI at `/openapi.json`. Example payloads in `contracts/ai/` are parsed by both Pydantic and Zod tests.

| Method & path | Request → Response |
|---|---|
| `GET /health` | `200 {status:"ok"}` |
| `GET /ready` | `{db:"ok"\|"down", ollama:"ok"\|"degraded", models:{chat:bool, embed:bool}}` — 503 only if db down |
| `POST /v1/extract` | `{ question:{id,text,type,maxSelect?,options:[{value,label}]}, text }` → `{ intent:"answer"\|"faq"\|"back"\|"restart"\|"off_topic", value: string\|string[]\|null, confidence: 0..1 }`. Python guarantees `value ⊆ allowed values` else `value:null, confidence:0`. Budget 8 s. |
| `POST /v1/faq` | `{ text, cardIds?: string[] }` → `{ answer, sources:[{cardId\|null, section}], grounded:boolean }`. Budget 20 s. Not grounded → polite "I don't have that information". |
| `POST /v1/explain/stream` (SSE) | `{ cardId, profileSummary, facts:{cardName, issuer, network, joiningFee, effectiveAnnualFee, estimatedAnnualBenefitRs, netAnnualValueRs, breakdown:[{label,amountRs}], reasons[], caveats[]} }` → events `token {text}` (**only text from sentences already verified**), then `done {verified:true}` or `fallback {reason}`. Budget 20 s. |
| `POST /v1/search` | `{ query, cardIds?, k? }` → `[{cardId, section, content, similarity}]` (debug/admin) |
| CLI | `uv run python -m cardwise_ai.ingest` — reads `cards` + `data/glossary.md`, chunks, embeds changed chunks, upserts `card_chunks` |

Node's `ai-client` timeouts are slightly above the Python budgets (extract 10 s, faq 22 s, explain 25 s) and sit behind a circuit breaker (open after 3 consecutive failures for 30 s; half-open probe).

## 6. Graceful degradation matrix
| Failure | Behaviour |
|---|---|
| Deterministic parser can't read free text **and** AI unavailable/low confidence | `clarify` turn: re-present the option buttons. Flow continues. |
| AI unavailable during explanation | Node emits SSE `fallback` with templated explanation from `reasons[]`. |
| AI unavailable during FAQ | Node answers via Postgres full-text search over `card_chunks` (Node-side SQL, read-only) with a short canned lead-in; else "I can't answer that right now — here's a glossary link". |
| Embedding fails inside AI service | AI service falls back to full-text search itself, flags `grounded` accordingly. |
| Ollama slow | Python semaphore + timeouts; Node UI shows "Still thinking…" then fallback. |
| Number check fails mid-stream | AI service stops, emits `fallback`; client replaces any partial text with the template. |
| Invalid LLM JSON | One stricter retry; then treated as failure. |
| AI service up, Ollama down | `/ready` of AI = `ollama: degraded`; same as AI unavailable for chat features. |
| DB down | Node `/ready` 503; errors use the envelope; AI service `/ready` 503. |

## 7. Cross-cutting
- **Validation:** Zod at Node boundaries (env, requests, AI responses, JSONB reads); Pydantic at Python boundaries (env, requests, LLM output).
- **Auth between services:** shared secret header, compared in constant time; service reachable only on the private network.
- **Request IDs:** generated at Node, passed as `X-Request-Id`, logged by both.
- **Config:** `config/env.ts` (Node) and `pydantic-settings` (Python) fail fast.
- **Graceful shutdown:** Node drains in-flight requests and closes pools; Python lifespan closes the DB pool and Ollama client.
- **Privacy:** Node redacts PII-like strings *before* storing or forwarding text to the AI service; neither service logs raw user text.
