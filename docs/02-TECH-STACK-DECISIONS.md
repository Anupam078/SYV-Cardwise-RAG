# 02 — Tech Stack & Architecture Decisions (Justification)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

**Status:** Accepted for MVP (revision 2: hybrid Node.js + Python) · **Date:** 2026-12-08
**Purpose:** Record *what* we chose, *why*, what we rejected, and *when to revisit*, based only on what we know today.

---

## 1. What we know (inputs)

### From the discussion document (`Financial_Product_ai_dIscussion.docx`)
| # | Fact | Implication |
|---|------|-------------|
| F1 | MSME/B2C financial products; credit cards first, then debit card, insurance, compliance. | Design must be **product-agnostic**: "repository + questionnaire + recommendation + buy redirect" is reusable. |
| F2 | "Static Query – checklist/questionnaire" **and** "RAG/LLM – Dynamic Query". | Two modes: guided checklist (deterministic) and free-form Q&A (RAG). Keep them separate. |
| F3 | Credit card flow = Repository (RAG) → Questionnaire → Recommendation Engine → Selling proposition with Buy/redirect → Cashback benefits. | These become explicit modules. |
| F4 | Questionnaire: limit, monthly spend, online shopper (Flipkart/Myntra/Amazon/other), joining fee ≤ ₹500 / free cards, UPI on credit card (RuPay), EMI conversion. | Maps to the 10 questions in `04`. |
| F5 | "We build our own RAG/LLM"; OpenAI, Claude, Grok, DeepSeek listed. | LLM vendor undecided long-term → provider abstraction mandatory. |
| F6 | Website = Next.js, App = React Native, Backend = Node.js **shared** by both, Admin portal, DB = MongoDB **or** PostgreSQL. | One Node API serves all clients. DB choice decided below. |
| F7 | Financial institutions sell the products; "Risk Management" noted. | Regulated-adjacent: auditability, no guarantees, minimal personal data. |

### From the project brief (you)
| # | Fact | Implication |
|---|------|-------------|
| B1 | Simple RAG chatbot, ~5–10 questions, recommends credit cards. | Small MVP; architecture is for what comes after. |
| B2 | Local **Ollama** model. | Self-hosted open-weight models. |
| B3 | Deploy on **Render**. | Docker services, Render Postgres, private networking. |
| B4 | Backend is **Node.js**, later on **AWS**. | Containerised, 12-factor, portable. |
| B5 | Decisions favour **reliability**. | Deterministic core; the LLM is never a single point of failure. |
| B6 | Dataset can be tiny sample JSON. | Seed JSON → Postgres; clearly labelled sample data. |
| B7 | **(revised)** Product backend stays Node.js, but the **RAG / AI part can be Python** and use Python's AI frameworks. We build it together step by step; the user wants to learn how RAG works. | Hybrid architecture (D14). Prefer transparent, hand-built RAG over framework magic so the learning is real. |

### Verified platform facts (checked 2026-12-08; re-verify before budgeting)
- Render has **no GPU**; private services can run custom Docker images and attach persistent disks. Listed sizes include 2 GB (Standard), 4 GB (Pro), 8 GB (Pro Plus); newer plan IDs (e.g. `2c-8g`) exist. Free web services spin down after ~15 min idle and **cannot attach disks**. Disk storage ≈ $0.25/GB/month. See https://render.com/pricing.

---

## 2. Decision summary

| Area | Decision | One-line reason |
|------|----------|-----------------|
| **Core principle** | **Deterministic core, LLM at the edges** | Ranking and money estimates never depend on a probabilistic model. |
| **Topology** | **Node.js product API + Python AI service + Postgres + Ollama** | Node owns the product (B4/F6); Python owns RAG/LLM (B7). See D14. |
| Product backend | **Node.js (LTS) + TypeScript strict + Fastify 5 + Zod** | Mandated; shared types with web/RN. |
| AI service | **Python 3.12+ · FastAPI · Pydantic v2 · uvicorn** | Best-fit Python framework for a small typed JSON/SSE service (D15). |
| Python tooling | **uv** (deps/venv), **ruff** (lint/format), **mypy** (strict), **pytest** (+ pytest-asyncio, respx) | Fast, modern, reproducible. |
| Ollama client | **Official `ollama` Python library** (`AsyncClient`) | Native async, streaming, embeddings, JSON-schema `format`. |
| RAG orchestration | **Thin hand-written layer** (chunker, embedder, retriever, prompts, checks) — **no LangChain/LlamaIndex in MVP** | Corpus is ~100 chunks; we need determinism, checks and learning value (D16). |
| Structured output | **Ollama JSON-schema `format` + Pydantic validation** | No extra library; one retry then fallback. |
| Database | **PostgreSQL + pgvector** | Catalogue + vectors + sessions in one reliable store. |
| Schema/migrations | **Drizzle (Node) owns the whole schema**, incl. `card_chunks` | One migration tool; Python never alters schema. |
| AI-service DB access | **psycopg 3 + pgvector-python**, async pool | Direct, minimal; no ORM needed for one table. |
| LLM models | Chat `qwen2.5:3b-instruct`, embeddings `nomic-embed-text` (both configurable) | Small, CPU-friendly; benchmark in the AI phase. |
| Service-to-service | **Internal REST/JSON + SSE** with shared secret header; contract fixtures tested by both sides | Simple, debuggable, works on Render and AWS. |
| Questionnaire & recommendation | **Pure TypeScript in Node** | Must work when the AI service is down (D14). |
| Web | **Next.js App Router + TS + Tailwind** (UI only; vibe-coded) | Mandated. |
| Mobile (later) | **React Native** → same Node API | Mandated. |
| Repo | **Monorepo**: pnpm workspace (`apps/*`, `packages/shared`) + `services/ai` (uv project) | One repo, two toolchains, one CI. |
| Packaging | Docker per service | Identical on laptop, Render, AWS. |
| MVP hosting | **Render**: web, api, ai (private), ollama (private+disk), Postgres | Mandated. |
| Target hosting | **AWS: ECS Fargate (api, ai, web) + RDS PostgreSQL + ALB**; IaC with CDK (TS) | Mandated. |
| Testing | Vitest (Node), pytest (Python), shared contract fixtures, golden personas | Locks behaviour on both sides. |
| Logging | pino (Node), structlog or stdlib JSON logging (Python), request-ID propagated | CloudWatch-ready. |

---

## 3. Decisions in detail

### D1. Deterministic core, LLM at the edges ⭐
The questionnaire flow, eligibility filters, scoring, ranking, ₹ estimates, fees and redirect URLs are plain code (Node). The LLM only (a) extracts answers from free text, (b) explains results, (c) answers FAQs via RAG.
**Why.** A 3B model on CPU will sometimes time out, mis-parse or hallucinate; money ranking must not inherit that (B5). Deterministic output is auditable (F7) and fast; it also maps exactly to F2's "static checklist" vs "dynamic RAG".
**Rejected.** LLM-agent chooses cards (non-deterministic, can invent fees). LLM-generated questions (flow unpredictable).
**Revisit when** we have conversion data and want learned ranking (that would be a Python ML component, see D14).

### D2. Node.js + TypeScript + Fastify (product backend)
Mandated by F6/B4. Strict TS catches the bugs AI-assisted code tends to introduce; Fastify + Zod validate at the edge, are fast, and make SSE simple. Zod schemas in `packages/shared` give web and React Native the same types.
**Rejected.** NestJS (heavier than the MVP needs). Express (no built-in typing/validation story).

### D3. PostgreSQL + pgvector (not MongoDB)
| Criterion | PostgreSQL + pgvector | MongoDB |
|---|---|---|
| Structured, filterable catalogue | ✅ typed columns + constraints | ✅ but no schema guarantees |
| Vector search for RAG | ✅ same DB | ⚠️ Atlas Vector Search or separate store |
| Lead/click tracking, future commissions (ACID) | ✅ | ⚠️ more care |
| Admin CRUD integrity | ✅ constraints/FKs | ⚠️ app-level |
| Flexible fields for new products | ✅ JSONB | ✅ native |
| Render now | ✅ managed | ⚠️ self-run + disk, or Atlas |
| AWS later | ✅ RDS/Aurora (pgvector) | ⚠️ Atlas or DocumentDB (not fully compatible) |
**Why.** One datastore = one backup, one security boundary, one migration. JSONB covers flexibility.
**Revisit when** catalogues become highly heterogeneous *and* JSONB queries get awkward.

### D4. Ollama, accessed **only** from the AI service
The Node API never talks to Ollama. The AI service wraps Ollama behind a small Python `Protocol` (`LLMProvider`: `chat`, `chat_stream`, `embed`, `health`); a second provider (Bedrock/OpenAI/Claude) is a new class + env var, with no change to Node or to the RAG code. Every call has a timeout, a concurrency cap (`asyncio.Semaphore`), schema-validated outputs and a deterministic fallback.
**Models.** Defaults `qwen2.5:3b-instruct` and `nomic-embed-text` (768-dim), env-configurable. The landscape moves fast; the AI-service phase includes an eval script (JSON validity, extraction accuracy, p50/p95 latency) and records the winner in `DECISIONS-LOG.md`.
**Rejected.** Hosted LLM APIs from day one (contradicts B2). Fine-tuning (no data yet).

### D5. The Render ↔ Ollama reality
- No GPU on Render → **CPU-only** inference; expect seconds-per-sentence.
- Ollama must be a **Docker private service + persistent disk** → **no free tier** for it.
- 3B 4-bit model needs roughly 2–3 GB RAM plus context: **start at 8 GB** (or ~1–1.5B model on 4 GB). Rough sizing — validate in the deploy phase.
- `OLLAMA_KEEP_ALIVE=-1`, `OLLAMA_NUM_PARALLEL=1`, warm-up on AI-service start.
**Consequence:** D1 (core works with LLM off); results appear instantly and the narrative streams in afterwards; the AI service is a swappable edge.
**Fallback for demos:** run Ollama on a dev machine/GPU box and point `OLLAMA_BASE_URL` at it, or switch provider.

### D6. pgvector for RAG storage; who owns what
Corpus ≈ 100 chunks; a dedicated vector DB is pure overhead. HNSW + cosine in Postgres, filterable by `card_id` in the same SQL.
**Ownership:** Drizzle (Node) creates all tables including `card_chunks`; Node seeds `cards`. The **AI service owns the contents of `card_chunks`** (ingest + retrieve) and reads `cards` read-only. Use a separate DB role for the AI service (SELECT on `cards`; full on `card_chunks`; nothing else) — least privilege.

### D7. Config-driven questionnaire state machine (Node)
`data/questionnaire.json` + a small interpreter. Guarantees 9–10 questions, admin-editable later, reusable for other products (F1). The LLM may *extract* an answer; it cannot add, skip or reorder questions.

### D8. Pure-function recommendation engine (Node)
Hard filters → weighted score → top 3 with a breakdown; versioned and stored for audit (F7). Details in `04`. A Python reference implementation (`docs/reference/engine_prototype.py`) is the numerical oracle for tests.
**Rejected.** Similarity-only matching (ignores caps, fees, eligibility).

### D9. Monorepo; UI/API boundary
`apps/web` has no business logic and calls the Node API directly (CORS allow-list). `packages/shared` holds Zod schemas; React Native reuses them later. The **browser never calls the AI service**.

### D10. Sessions in Postgres, no Redis (yet)
Stateless API instances; Redis added only when needed. Known limit: in-memory rate limiting is per instance — fine for one Render instance; move to a shared store before running >1 task on AWS.

### D11. SSE for streaming
Simple, proxy-friendly, one-directional. AI service → Node → browser: Node relays the SSE stream (or proxies it through, adding session checks). Messages are plain POSTs.

### D12. Docker + 12-factor
All config via env; no local state; health endpoints; graceful shutdown. Render-specific files only in `infra/render`.

### D13. AWS target (post-MVP)
ECS Fargate (api, ai, web) behind ALB (idle timeout ≥ 60 s for SSE) · RDS PostgreSQL + pgvector · Secrets Manager · CloudWatch · ECR · CDK (TS). LLM: GPU EC2 running Ollama in a private subnet, **or** a Bedrock provider class in the AI service. Fargate over Lambda because of SSE, connection pooling and long LLM calls; not EKS because of operational overhead.

### D14. Hybrid architecture: Node product API + Python AI service ⭐ (new)
**Choice.** Two application services behind one Postgres:

| Responsibility | Node API (`apps/api`) | Python AI service (`services/ai`) |
|---|---|---|
| Public REST API for web/RN | ✅ only this is public | ❌ internal only |
| Questionnaire state machine, sessions | ✅ | ❌ |
| Recommendation engine, scoring | ✅ | ❌ (reference oracle only) |
| Catalogue, seeding, redirect, click log | ✅ | ❌ |
| Schema & migrations (Drizzle) | ✅ | ❌ (consumer) |
| Deterministic parsing ("40k" → band), PII redaction | ✅ | ❌ |
| Embeddings, chunking, ingestion, retrieval | ❌ | ✅ |
| Answer extraction from free text (LLM) | ❌ | ✅ |
| FAQ answers (RAG) | ❌ | ✅ |
| Recommendation explanations (grounded, streamed) | ❌ | ✅ (facts supplied by Node) |
| Ollama / future LLM providers | ❌ | ✅ |

**Why.**
- Python has the strongest AI ecosystem and learning material (B7); Node stays the single product backend (F6/B4).
- Keeping the engine and flow in Node preserves the reliability property: **if the AI service or Ollama is down, the checklist product still works** end-to-end.
- Clear seam: the AI service is stateless apart from `card_chunks`, easy to scale, swap, or later extend with Python ML (e.g. learned ranking) without touching the product API.

**Costs (accepted).** Two deployables per environment; a network hop and another failure point (handled by timeouts + circuit breaker in Node's `ai-client`); two toolchains in CI; contract drift risk.
**Mitigations.** Contract fixtures in `contracts/ai/*.json` parsed by both Pydantic (Python tests) and Zod (Node tests); FastAPI's OpenAPI as the source of truth; version header `X-Contract-Version`; shared secret `X-Internal-Token` on every internal call; request-ID propagation.
**Rejected.** (1) *All-Node AI* — loses the Python ecosystem you want to learn. (2) *All-Python backend* — contradicts F6/B4 and the shared Node backend for web/RN/admin. (3) *Engine in Python* — would make the product depend on the AI service for core results; revisit only if ML ranking is adopted (then keep a Node fallback to the deterministic engine).
**Revisit when** the team wants ML-based ranking, or when Python's footprint grows enough to justify moving more into it.

### D15. Python framework: FastAPI + Pydantic v2 (new)
| Option | Verdict | Reason |
|---|---|---|
| **FastAPI** | ✅ chosen | Async-native (matches Ollama streaming and DB pool), Pydantic models double as request/response schemas **and** Ollama JSON-schema outputs, auto OpenAPI for the contract, huge community, first-class testing. |
| Flask | ❌ | Sync by default; no typed models/OpenAPI out of the box. |
| Django (+DRF) | ❌ | ORM/admin/auth we don't need; our schema is owned by Drizzle. |
| LangServe / LangGraph server | ❌ | Ties the service shape to LangChain; unnecessary indirection. |
| Litestar / Starlette | ➖ | Fine, but smaller ecosystem; FastAPI is built on Starlette anyway. |
Supporting: **uvicorn** (ASGI), **httpx**/**respx** (tests), **psycopg[binary,pool]** + **pgvector**, **pydantic-settings** (env config), **structlog** or stdlib JSON logging. Streaming uses a plain `StreamingResponse` with `text/event-stream` (no extra dependency). Python 3.12+; pin versions with `uv.lock`; verify current versions when scaffolding.

### D16. RAG: hand-built thin layer, no LangChain/LlamaIndex in MVP (new)
| Option | Verdict | Reason |
|---|---|---|
| **Custom (chunker + Ollama embed + pgvector SQL + prompts)** | ✅ chosen | ~300 lines; every step visible (best for learning); full control over determinism, timeouts, grounding checks and fallbacks; no framework version churn. |
| LlamaIndex | ➖ best alternative later | Excellent for many documents/PDF loaders and advanced retrieval. Overkill for 12 structured cards; adopt if we ingest brochures/PDFs/terms-and-conditions at scale. |
| LangChain / LangGraph | ❌ for MVP | Heavy abstractions, frequent API changes; agent graphs are exactly what D1 avoids. |
| Haystack | ➖ | Good pipelines, more than we need. |
| Instructor / Outlines (structured output) | ❌ | Ollama's native JSON-schema `format` + Pydantic already does this. |
| Vector DBs (Chroma, Qdrant, Pinecone) | ❌ | pgvector already present (D6). |
**Teaching benefit.** You will build: chat call → embeddings → cosine similarity by hand → in-memory RAG → pgvector RAG → structured extraction → grounded streaming with number checks. Afterwards, adopting LlamaIndex/LangChain is a choice you can evaluate with understanding rather than faith.
**Revisit when** the corpus or document types grow (PDFs, web pages, hundreds of products), or when re-ranking/hybrid search becomes necessary.

---

## 4. Assumptions & open questions
| # | Assumption / question | If wrong |
|---|---|---|
| A1 | Sample data acceptable for MVP demo. | Real catalogue ingest + admin CRUD earlier. |
| A2 | No personal data collected in MVP. | Consent capture, encryption, retention, legal review (India DPDP Act) before lead capture. |
| A3 | English only. | i18n + multilingual embedding model. |
| A4 | "Buy" = redirect to issuer/partner URL with click tracking. | Add affiliate adapter. |
| A5 | "Limit" captured via income band + score band + monthly spend. | Add explicit "desired limit" question. |
| A6 | Render CPU speed acceptable for the AI narrative. | D5 fallback. |
| A7 | Card terms change; catalogue needs an owner and `lastVerified`. | Admin portal + verification workflow. |
| A8 | One Python service (not several) is enough for all AI tasks. | Split by task if scaling needs differ. |

## 5. Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Small-model hallucination about fees/benefits | Medium | Numbers come from Node's engine and are injected as FACTS; the AI service verifies every ₹/% **sentence by sentence before streaming it**; on mismatch emit template fallback. |
| Prompt injection via user text | Medium | User text only in `user` role, truncated; LLM output can't alter scores/cards/URLs; output schema-validated; rendered as plain text. |
| Ollama cold start / OOM on Render | High | Right-size, keep-alive, warm-up, readiness shows degraded (not failed). |
| Two-service contract drift | Medium | Shared fixtures + OpenAPI + version header + contract tests in CI. |
| AI service outage | Medium | Node circuit breaker; deterministic fallbacks for every AI feature (docs/03 §6). |
| Presenting sample data as real | Medium | `isSample` flag drives a visible banner. |
| Regulatory exposure of card marketing | Unknown | Disclaimers; compliance review before production (F7). |
