# FinMatch: Master Guide

> **Use this document to present the project.** It records what we built, how it works, every important decision (and the alternatives we rejected), the flows, the failures we hit and how we fixed them, and the questions you are likely to be asked.
>
> Project folder: `cardwise/finmatch/` · Stack: Python 3.13, FastAPI, NumPy, vanilla HTML/JS · Data: 100% synthetic · Last updated: 2026-12-13

---

## Contents

0. [How to present this in a meeting](#0-how-to-present-this-in-a-meeting)
1. [Executive summary](#1-executive-summary)
2. [Requirements and where they came from](#2-requirements-and-where-they-came-from)
3. [Project history: CardWise v1 to FinMatch v2](#3-project-history-cardwise-v1-to-finmatch-v2)
4. [Architecture](#4-architecture)
5. [Key flows (sequence diagrams)](#5-key-flows)
6. [Decision log (ADR table)](#6-decision-log)
7. [Synthetic data](#7-synthetic-data)
8. [Recommendation engine (per product, with formulas)](#8-recommendation-engine)
9. [Collaborative "people like you" layer](#9-collaborative-people-like-you-layer)
10. [RAG: retrieval-augmented question answering](#10-rag-retrieval-augmented-question-answering)
11. [LLM strategy](#11-llm-strategy)
12. [Conversation design](#12-conversation-design)
13. [API reference](#13-api-reference)
14. [Web UI and admin dashboard](#14-web-ui-and-admin-dashboard)
15. [Security, privacy and compliance](#15-security-privacy-and-compliance)
16. [Testing and quality](#16-testing-and-quality)
17. [Deployment and operations](#17-deployment-and-operations)
18. [How to add a new product (extensibility)](#18-how-to-add-a-new-product)
19. [Failures, bugs and lessons learned](#19-failures-bugs-and-lessons-learned)
20. [Known limitations and roadmap](#20-known-limitations-and-roadmap)
21. [Anticipated questions (meeting Q&A)](#21-anticipated-questions)
22. [Glossary](#22-glossary)
23. [Command cheat sheet](#23-command-cheat-sheet)

---

## 0. How to present this in a meeting

**The 60-second pitch**

> "FinMatch is a Paisabazaar-style financial product marketplace with a recommendation engine and an AI assistant. A user answers 7-10 plain-language questions and gets the top 3 credit cards, health plans, term plans or personal loans, ranked on real rupee value, fees and eligibility, with a transparent score breakdown and an Apply button. At any point they can ask questions like 'what is a co-payment?' and get answers grounded in our catalog and knowledge base, with sources. The ranking is deterministic and auditable; AI only explains and answers, and every number the AI writes is checked against the data. It is one Python service, runs with or without an LLM, is fully tested and is deployed on Render."

**A 10-minute live demo script**

| Min | Show | Say |
|---|---|---|
| 0-1 | Home page | "Four products today, built on one platform. Adding a fifth is a config file and one class." |
| 1-4 | Type *"I need health insurance for my family"* in the smart box, then answer with a mix of clicks and typing: *"I am 38"*, *"we live in Pune"*, *"my wife has thyroid"*, *"10 lakh"*, *"around 25k a year"* | "Free text is parsed deterministically: no AI needed for '25k' or 'Pune'." |
| 3 | Mid-flow, type *"what is a pre-existing disease waiting period?"* | "A question mid-flow is answered from the knowledge base, then the bot returns to the pending question." |
| 4-6 | Results: open *Score breakdown and caveats* | "Every point of the score is explainable. Hard filters remove ineligible plans; caveats show the trade-offs." |
| 6 | Tick *Compare* on two results | "Comparison comes straight from structured catalog data, so no hallucination is possible." |
| 7-8 | **Ask AI** tab: *"Compare Nova Marketplace Plus vs Lotus Grocery Bills"*, then *"What is FOIR?"*, then *"Which card is best for me?"* | "Three routes: comparison table, grounded answer with sources, and hand-off to the advisor. We never let the LLM pick a product." |
| 8-9 | `/admin`: RAG inspector, search *"maternity waiting period"* | "You can see why each chunk was retrieved: BM25, TF-IDF and the fused rank." |
| 9-10 | `/docs` (Swagger) | "The same API serves this site, the Next.js site, the React Native app or partners." |

---

## 1. Executive summary

| | |
|---|---|
| **What** | A multi-product financial recommendation platform (credit cards, health insurance, term life insurance, personal loans) with a guided advisor chat, a RAG-based "Ask AI" assistant, comparison, apply-redirect tracking and an admin dashboard. |
| **Who it is for** | Retail (B2C) users in India choosing a financial product; the business team running a marketplace like Paisabazaar or BankBazaar. |
| **Core principle** | *Deterministic core, AI at the edges.* Eligibility, prices, rupee estimates and ranking are plain, tested code. AI (optional) only parses free text, explains results and answers questions, and every number it writes is verified. |
| **Data** | 114 synthetic products (40 cards, 30 health plans, 24 term plans, 20 loans), 6,000 synthetic users, about 22,500 simulated interactions, 58 knowledge-base articles, 44 retrieval-evaluation questions. All fictional. |
| **Quality** | 63 automated tests (all passing). The credit-card engine matches the v1 golden personas exactly (10/10). Retrieval: **Hit@1 93%, Hit@3 100%, MRR 0.96**. The collaborative model recovers hidden ground-truth appeal (Spearman 0.54-0.81). |
| **Runs on** | One Python process, about 120 ms startup, roughly 100 MB RAM. Works with **no LLM** (default), local **Ollama**, any **OpenAI-compatible** API (OpenAI, Groq, DeepSeek, Grok) or **Claude**, chosen by one environment variable. |
| **Deployed** | https://finmatch-app.onrender.com (Render, Docker web service, free plan). See [section 17](#17-deployment-and-operations). |

---

## 2. Requirements and where they came from

### 2.1 Source: `Financial Product ai dIscussion.docx` (the business brief)

| Brief says | How FinMatch delivers it |
|---|---|
| Financial products for MSME/B2C: lending (personal loan…), insurance (health, life), credit/debit cards, compliance | 4 products live (credit card, health, term life, personal loan); plug-in architecture for the rest ([section 18](#18-how-to-add-a-new-product)) |
| "Static Query: checklist, questionnaire, kind of chatbot" | Config-driven questionnaire state machine per product ([section 12](#12-conversation-design)) |
| "RAG / LLM: Dynamic Query" | Ask AI and mid-flow questions: hybrid retrieval + optional LLM + grounding ([section 10](#10-rag-retrieval-augmented-question-answering)) |
| Credit-card example: repository, questionnaire (limit, monthly spend, online shopper, Flipkart/Myntra/Amazon, joining fee up to ₹500 / free cards, UPI on RuPay, EMI conversion), recommendation engine, selling proposition with a Buy redirect, cashback benefits | Exactly the 10 credit-card questions; engine computes cashback in ₹; result cards show highlights; `/go/...` redirect with click logging |
| "How to structure the LLM? Can we build our own?" LLMs listed: OpenAI, Claude, Grok, DeepSeek | Provider abstraction: `none` / `ollama` (our own self-hosted model) / `openai` (covers OpenAI, Grok, DeepSeek, Groq) / `anthropic` (Claude). Switch by env var, no code change |
| Website Next.js, App React Native, shared backend, admin portal, DB Mongo or Postgres | One JSON API (with OpenAPI docs) any client can use; built-in web UI and admin page; storage behind a class (SQLite now, Postgres later) |
| Financial institutions sell the products; risk management | Auditability (deterministic, versioned engine, excluded-product reasons), no approval promises, caveats on every result |

### 2.2 Source: the project brief and this round's ask

* Build a RAG chatbot that asks 5-10 questions and recommends products, using sample data.
* **This round:** "complete it from scratch to a final RAG project and recommendation system for different things like insurance and credit cards, using synthetic data; an architecture where we can add anything (we are a near competitor of Paisabazaar); in my preferred stack, Python; a master document of all architecture, decisions, flows, failures and questions; deploy on Render and share a link."

### 2.3 Non-functional requirements we set ourselves

| NFR | Target | Achieved |
|---|---|---|
| Works with AI down | 100% of flows | Yes: the default mode has no LLM; with an LLM, every call has a fallback + circuit breaker |
| Determinism | Same answers, same output | Yes: tested |
| Latency (no LLM) | p95 < 300 ms | ~5-40 ms per API call locally; startup ~120 ms |
| Hallucinated numbers shown to users | 0 | Grounding check rejects any LLM text with an unverified number |
| Cost to run the demo | ₹0 | Render free tier, no LLM API needed |
| Add a product | < 1 day | One JSON + one class + catalog generator |

---

## 3. Project history: CardWise v1 to FinMatch v2

**CardWise v1** (folder `cardwise/`, built 8-10 Dec 2026) was a credit-card-only recommender:

* Node.js + Fastify product API (questionnaire, engine, sessions), a separate Python FastAPI "AI service" (RAG, Ollama), a Next.js static web app, and a pnpm + uv monorepo.
* 12 fictional cards, 10 questions, a Python reference prototype of the engine, and 10 golden personas.
* Status when we picked it up: S0-S2 done (Node core, Python AI service); integration, UI and deployment not finished.

**Why we rebuilt as FinMatch v2 (Python only):**

| Reason | Detail |
|---|---|
| User's preferred stack is Python | Explicit ask in this round |
| Scope grew from one product to a marketplace | v1 module names and schemas were card-specific; v2 has a product plug-in contract |
| Two services + two toolchains was the main source of unfinished work | Contracts, tokens, circuit breakers between Node and Python, two deploys. One Python service removes a network hop and a class of failure |
| Render free tier cannot host Ollama | v1 depended on Ollama for FAQ; v2 is fully functional without any LLM |

**What we kept from v1 (and proved we kept it):**

* The credit-card questionnaire, the engine formulas and the 12 original cards. `tests/test_credit_card_golden.py` re-runs the 10 v1 golden personas: **10/10 match** (same ranking, score within ±1.0, net value within ₹1).
* Key v1 decisions: deterministic core; fictional data; grounding with an entity-scoped check (from v1's "2 ↔ 16 lounge swap" experiment); no LLM-driven ranking; allow-listed redirects.
* v1 code is untouched in the repo for reference.

---

## 4. Architecture

### 4.1 System context

```mermaid
flowchart LR
    U[User browser / mobile app / partner] -->|HTTPS JSON| API
    subgraph FinMatch service (one Python process)
      API[FastAPI routes] --> CHAT[Chat orchestrator]
      API --> QA[QA service: router + RAG]
      API --> REC[Hybrid recommender]
      CHAT --> QN[Questionnaire state machine + parser]
      CHAT --> REC
      CHAT --> QA
      REC --> ENG[Product engines x4 - plug-ins]
      REC --> COL[Collaborative signal]
      QA --> IDX[Hybrid index: BM25 + TF-IDF + dense]
      QA --> LLM[LLM provider: none / ollama / openai / anthropic]
      API --> DB[(SQLite: sessions, events)]
    end
    ENG --> CAT[(Catalog JSON - synthetic)]
    IDX --> CAT
    IDX --> KB[(Knowledge base markdown)]
    COL --> LOGS[(Interaction logs - synthetic)]
    LLM -. optional .-> EXT[Ollama / OpenAI / Groq / Claude]
```

### 4.2 Layers and responsibilities

| Layer | Module | Responsibility | Depends on |
|---|---|---|---|
| Config | `app/config.py` | All settings from env vars (12-factor) | - |
| Core | `app/core/questionnaire.py` | Generic questionnaire state machine (askIf, validation, back, pruning) | - |
| Core | `app/core/parser.py` | Deterministic free-text parsing ("40k", "1.5 lakh", "amazon and myntra") | questionnaire |
| Core | `app/core/product.py` | `ProductModule` plug-in contract, `Recommendation`, `Document`, formatting | questionnaire |
| Products | `app/products/*.py` | One engine per product: filters, pricing, scoring, reasons, RAG chunks | core |
| RecSys | `app/recsys/collaborative.py`, `recommender.py` | Learn engagement lift from logs; blend a bounded bonus into the engine score | products |
| RAG | `app/rag/{text,lexical,index,qa,grounding}.py` | Tokenise, BM25, TF-IDF, RRF fusion, routing, extractive/LLM answer, number verification | products, llm |
| LLM | `app/llm/providers.py` | Provider abstraction + circuit breaker + timeouts | config |
| Storage | `app/storage/db.py` | Sessions and events (SQLite, swappable) | - |
| Services | `app/services/chat.py` | Conversation orchestration (decision ladder) | all of the above |
| Composition | `app/container.py` | Builds everything once at startup (simple dependency injection) | all |
| HTTP | `app/main.py` | REST API, redirect, static UI, security headers, request IDs | container |
| UI | `app/web/` | Single-page web app + admin dashboard (no build step) | API |

**Dependency rule:** arrows only point down. Engines know nothing about HTTP, RAG or LLMs, which is why they are pure and easy to test.

### 4.3 Repository layout

```
finmatch/
├── app/
│   ├── main.py                 FastAPI app: routes, middleware, static UI
│   ├── container.py            builds registry, index, LLM, recommender, DB
│   ├── config.py               Settings (env vars)
│   ├── core/                   questionnaire.py · parser.py · product.py
│   ├── products/               credit_card.py · health_insurance.py · term_life.py · personal_loan.py · common.py
│   ├── recsys/                 collaborative.py · recommender.py
│   ├── rag/                    text.py · lexical.py · index.py · qa.py · grounding.py
│   ├── llm/                    providers.py
│   ├── services/               chat.py
│   ├── storage/                db.py
│   └── web/                    index.html · admin.html · static/{app.js, styles.css}
├── data/
│   ├── questionnaires/         one JSON per product (questions, options, bands, aliases)
│   ├── knowledge_base/         markdown articles per topic (RAG source)
│   ├── generated/              synthetic catalogs, users, interactions, eval set, manifest
│   └── legacy/                 CardWise v1 seed cards, golden personas, v1 questionnaire
├── scripts/
│   ├── generate_synthetic_data.py
│   └── evaluate_rag.py
├── tests/                      63 tests: core, engines, golden parity, RAG, API
├── docs/MASTER_GUIDE.md        this file
├── Dockerfile · render.yaml · requirements*.txt · pyproject.toml · .env.example
```

### 4.4 Runtime characteristics

| Metric | Value (measured locally, no LLM) |
|---|---|
| Startup (load 4 catalogs, build 738-chunk index, fit collaborative model) | ~120 ms |
| Index | 738 chunks (680 catalog + 58 KB), 3,637 TF-IDF features |
| Typical API latency | 5-40 ms |
| With Ollama llama3.1 8B on a laptop CPU/GPU | 8-19 s per generated answer; 1-2 s for embeddings warm-up |

---

## 5. Key flows

### 5.1 Guided advisor (questionnaire to results)

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API (main.py)
    participant C as ChatService
    participant Q as Questionnaire + Parser
    participant R as HybridRecommender
    participant E as Product engine
    participant D as DB
    B->>A: POST /api/sessions {productType}
    A->>C: start()
    C->>D: create session, log session_start
    C-->>B: intro + first question + progress
    loop each question
      B->>A: POST /answer {questionId, value}  or  POST /message {text}
      A->>C: answer() / message()
      C->>Q: parse (if text) then validate + submit, prune askIf answers
      C->>D: save answers
      C-->>B: ack + next question (or results)
    end
    C->>R: recommend(module, answers)
    R->>E: recommend(answers, top_n+4)  [pure, deterministic]
    R->>R: add community bonus (bounded), re-rank, cut to top 3
    C->>D: log session_complete + impressions
    C-->>B: results (metrics, reasons, caveats, score parts, applyUrl)
```

### 5.2 The free-text decision ladder (inside `ChatService.message`)

```mermaid
flowchart TD
    T[User text] --> R{restart/reset?}
    R -- yes --> RS[clear answers]
    R -- no --> P[Deterministic parser]
    P -->|back| BK[go back one question]
    P -->|answer| V[validate + submit] --> N[next question]
    P -->|none| QQ{looks like a question?}
    QQ -- yes --> RAG[RAG answer + re-ask pending question]
    QQ -- no --> L{LLM configured?}
    L -- yes --> X[LLM extraction: value must be in allowed options] -->|valid| V
    X -->|invalid / error| CL
    L -- no --> CL[Clarify + show options again]
```

Cheapest and safest first: the parser is free, instant and cannot hallucinate. The LLM is the last resort and can only choose from the allowed options.

### 5.3 Ask AI (RAG)

```mermaid
flowchart TD
    Q[Question] --> EN[Entity detection: product names, exact then fuzzy]
    EN --> RT{Route}
    RT -->|2+ products and compare / vs / or| CMP[Comparison table from catalog]
    RT -->|which / best / recommend, no product named| ADV[Hand off to advisor questionnaire]
    RT -->|otherwise| RET[Hybrid retrieval]
    RET -->|product named| F1[Search only that product's chunks, name removed from query]
    RET -->|no product| F2[Search product-type chunks + KB, boost KB for definitions]
    F1 --> G{any hit above relevance gate?}
    F2 --> G
    G -- no --> NA[Honest 'I don't have that information']
    G -- yes --> LL{LLM configured?}
    LL -- no --> EX[Extractive answer: best chunks verbatim + sources]
    LL -- yes --> GEN[LLM answer from chunks only] --> CHK{Grounding check}
    CHK -- pass --> OUT[LLM answer + sources, marked verified]
    CHK -- fail --> EX
```

### 5.4 Apply (selling proposition)

`GET /go/{productType}/{productId}?sid=...` looks up the product in the catalog (never a URL from the request), checks the host against `REDIRECT_ALLOWED_HOSTS` (blocks open redirects), logs `apply_click` and returns a 302 to the provider. In production this is where affiliate/lead tracking plugs in.

---

## 6. Decision log

Each row: what we decided, why, what we rejected, and when to revisit. **⭐ = the decisions most worth explaining in a meeting.**

| # | Decision | Why | Rejected alternatives | Revisit when |
|---|---|---|---|---|
| D1 ⭐ | **Deterministic core, AI at the edges.** Engines decide eligibility, price, value, rank; AI only parses, explains, answers | Finance needs reproducible, auditable numbers; LLMs (especially small CPU ones) hallucinate and drift; a regulator or partner can ask "why was this shown?" | LLM agent picks products; LLM-generated questions | We have conversion data for a learned ranker (still with hard filters) |
| D2 ⭐ | **Python-only, one service** (FastAPI) | User's preferred stack; best AI/ML ecosystem; one deploy instead of three; removes the Node↔Python contract | v1 hybrid Node API + Python AI service; Django; Flask | Team needs separate scaling of AI vs product API |
| D3 ⭐ | **Product plug-in architecture** (`ProductModule` + questionnaire JSON + catalog JSON) | Marketplace must add products fast; chat, RAG, admin, API iterate over the registry | One generic rules engine configured purely in JSON/YAML | >10 products share most logic; consider a declarative scoring DSL |
| D4 | **Questionnaires are data (JSON)**, interpreted by one state machine | Business can edit questions/options/aliases without code; guarantees order and askIf rules | Hard-coded flows; LLM-driven questioning | Admin UI for editing questionnaires |
| D5 ⭐ | **Hard filters + weighted 0-100 score + reasons/caveats** per product | Transparent, explainable, tunable weights; excluded products get a recorded reason | Pure similarity matching (ignores eligibility/caps/fees); black-box ML | Enough outcome data to learn weights |
| D6 | **"Closest match" relaxation**: soft preferences (fee/budget) can be relaxed if fewer than 3 pass; eligibility never relaxed | Users prefer some answer over none, but we must never show products they can't get | Show nothing; relax eligibility | - |
| D7 ⭐ | **Synthetic data, generated by a seeded script** | No licensed real data; realism without legal risk; reproducible (seed 42); can generate edge cases and ground truth | Scraping real offers (legal/accuracy risk); hand-written JSON (too small) | Partner data feeds available |
| D8 ⭐ | **Simulate users and interactions with a hidden "appeal" per product** | Lets us build and *validate* a collaborative model before real traffic exists | No collaborative layer; random logs (nothing to learn) | Real click/conversion logs arrive (same code works) |
| D9 ⭐ | **Collaborative bonus is bounded (max 5/100) and only re-orders eligible products** | Captures "what people like you choose" without overriding economics or eligibility; shown separately in score parts | Pure collaborative filtering (cold start, popularity bias, unexplainable) | A/B tests show larger weight helps |
| D10 | **Position-bias correction + Bayesian shrinkage** in the collaborative model | Rank 1 gets clicked more regardless of quality; small segments are noisy | Raw CTR | Use full counterfactual learning-to-rank |
| D11 ⭐ | **Hand-built RAG** (BM25 + TF-IDF + optional dense, fused with RRF) in ~300 lines of NumPy | Small corpus (738 chunks); full control and explainability; zero heavy dependencies (fits Render free 512 MB); teaches how RAG works | LangChain / LlamaIndex; hosted vector DB; sentence-transformers + torch (~1 GB) | Corpus grows to tens of thousands of docs / PDFs |
| D12 ⭐ | **Chunks generated from structured catalog fields**, one concept per chunk, product name first | Every number in a chunk equals the catalog, so retrieval can't surface stale prose; name-first chunks match entity questions | Free-text product descriptions; fixed-size token windows | Unstructured documents (policy wordings) are added |
| D13 | **Reciprocal Rank Fusion** instead of weighted score sums | Rankers' scores are on different scales; RRF needs no calibration and is robust | Hand-tuned score weights | - |
| D14 | **Absolute relevance gate** (TF-IDF cosine ≥ 0.12, or dense ≥ 0.55) | RRF is relative, so it always returns something; the gate makes "I don't know" possible | Always answer with top-k | Tune with more eval data |
| D15 ⭐ | **Entity-aware retrieval**: detect product names (exact, then fuzzy), filter to that product, remove the name from the query | Fixed the biggest retrieval failure (name dominated the match), raising Hit@1 from 77% to 93% | Plain search over everything | - |
| D16 ⭐ | **Routing before retrieval**: compare → catalog table; "which is best" → advisor; else QA | LLMs are worst at multi-product ranking/comparison; structured data is always right | Let the LLM answer comparison/recommendation questions | - |
| D17 ⭐ | **Extractive answers by default; LLM optional and verified** | Works with zero cost and zero hallucination; the LLM makes answers fluent when available | LLM required | - |
| D18 ⭐ | **Grounding check**: every number in LLM text must exist in the sources; entity-scoped (a number in a sentence naming product X must be in X's facts); unit-aware (lakh/crore/%) | v1 experiment: a model swapped lounge visits 2 ↔ 16 between two cards; a plain check would have passed it | Trust the model; manual review | - |
| D19 | **Provider abstraction** (`none`/`ollama`/`openai`/`anthropic`) via env var | The brief lists OpenAI, Claude, Grok, DeepSeek and "our own"; avoid lock-in; switching vendors is config | SDK-per-vendor code paths; LangChain wrappers | - |
| D20 | **Circuit breaker** (3 failures → open 30 s) + timeouts on every LLM call | A slow/down model must not slow every request | Retry everything | - |
| D21 | **SQLite for sessions/events behind a `Database` class** | Zero setup; enough for one instance; the seam allows Postgres later | Postgres now (extra service, cost); in-memory dict (lost on restart, no analytics) | More than one instance, or durable analytics needed |
| D22 | **Vanilla HTML/JS UI served by FastAPI** | No Node build step; one deploy; the API stays the contract for a future Next.js/React Native app | Next.js (v1), Streamlit (not production-like), React SPA | Product team takes over the frontend |
| D23 | **Docker on Render** | Same image locally, on Render and on AWS (ECS) later; pinned Python version | Render native Python runtime (less portable) | - |
| D24 | **Synthetic data regenerated at Docker build** (deterministic) and also committed | Build fails early if generation breaks; files are reviewable in git | Generate at app start (slower, hidden) | - |
| D25 | **Indian conventions**: ₹ with Indian digit grouping (1,00,000), lakh/crore for cover amounts, CIBIL bands, FOIR, 80C/80D mentions | Target market | Western formats | Multi-country |
| D26 | **No personal data**: ranges instead of exact income, no name/phone/PAN | Privacy-by-design; DPDP Act friendliness; nothing to leak | Lead-capture forms (later, with consent) | Lead-gen feature with explicit consent |
| D27 | **Admin endpoints optionally token-protected** (`ADMIN_TOKEN`) | Demo stays easy to show; production can lock it | Full auth system now | Real users/partners |

---

## 7. Synthetic data

Generator: `scripts/generate_synthetic_data.py` (seed 42; about 2 s). Everything is fictional and labelled `isSample: true`.

### 7.1 What is generated

| File | Content | Size |
|---|---|---|
| `credit_card.json` | 12 original CardWise cards + 28 generated from 12 archetypes × 7 fictional banks | 40 cards |
| `health_insurance.json` | 6 archetypes (budget, family floater, comprehensive, senior, super top-up, young) × 6 fictional insurers | 30 plans |
| `term_life.json` | 4 archetypes × 6 fictional life insurers | 24 plans |
| `personal_loan.json` | 13 fictional lenders (bank / NBFC / fintech profiles) × 1-2 variants | 20 loans |
| `users_<product>.jsonl` | 1,500 synthetic users per product: complete questionnaire answers + segment | 6,000 users |
| `interactions_<product>.csv` | Impressions (top 5 shown), clicks, applications per user | ~22,500 rows |
| `hidden_appeal_<product>.json` | Ground-truth "appeal" per product used by the simulator (the model never reads it) | evaluation only |
| `rag_eval.json` | 32 catalog questions (templated per section) + 12 knowledge-base questions, each with the expected chunk id | 44 |
| `manifest.json` | Counts, seed, date (shown in admin) | - |

### 7.2 How realism is achieved

* **Archetypes, not uniform randomness.** Each product type has archetypes with realistic parameter ranges for India (for example a premium travel card: ₹2,499-2,999 fee, 1.5-2% base, 12-24 lounge visits, ₹75k-1L minimum income, 750+ score; an NBFC loan: 12.5-15% starting rate, 1.5-3% processing fee, 12-48 h disbursal).
* **Jitter within ranges** (rates ±15%, rounded to realistic steps such as 0.25%).
* **Consistency by construction**: fee waivers scale with the fee; RuPay ⇔ UPI enabled; secured cards have no score requirement; senior plans have entry age 60+, co-pay and shorter PED waits.
* **Insurer-level attributes** (claim settlement ratio, network size, solvency) are shared by all plans of one insurer, as in reality.
* **Legacy continuity**: the 12 v1 cards are included unchanged so the v1 golden tests still apply.

### 7.3 How users and interactions are simulated

1. A synthetic user walks the real questionnaire (uniform choice per question; 1-3 picks for multi-select; `askIf` respected).
2. The **real engine** ranks the catalog for that user; the top 5 are "shown".
3. Each product has a hidden **appeal** ~ N(0, 0.9) (think brand trust, app experience, approval odds).
4. Click probability = position bias (0.42, 0.24, 0.15, 0.09, 0.06 for ranks 1-5) × 2·sigmoid(appeal + (score−60)/20).
5. Application probability (given click) = 0.35·sigmoid(appeal).

This produces logs with the same shape as real logs, with a known truth to validate against ([section 9.3](#93-validation)).

### 7.4 Product schemas (key fields)

| Product | Key fields |
|---|---|
| Credit card | fees {joining, annual, annualWaiverSpend}, eligibility {minMonthlyIncome, minCreditScore}, rewards {type, baseRatePct, categoryRates[{category, ratePct, monthlyCapRs}], platformRates[…], upiRatePct}, features {upiEnabled, emiConversion {available, processingFeePct, interestAprPct}, loungeVisitsPerYear, fuelSurchargeWaiver}, benefits[], cashbackHighlights[], applyUrl |
| Health | covers[], sumInsuredOptions[], basePremium, min/maxEntryAge, pedWaitingYears, acceptsSeriousPed, copayPct, roomRent, maternity {covered, waitingYears, limit}, opdCover, restoreBenefit, noClaimBonusPct, networkHospitals, claimSettlementRatio |
| Term life | baseRatePerLakh, maxEntryAge, maxMaturityAge, minAnnualIncome, maxCoverMultiple, claimSettlementRatio, solvencyRatio, smokerLoading, riders[], riderCostPct, payoutOptions[], returnOfPremium |
| Personal loan | lenderType, rateMin/rateMax, processingFeePct (+cap), min/maxAmount, min/maxTenureMonths, minMonthlyIncome, minCreditScore, employmentTypes[], disbursalHours, prepaymentChargePct, lockInMonths |

---

## 8. Recommendation engine

### 8.1 Common pipeline (every product)

```
answers ──► hard filters (eligibility) ──► compute economics in ₹ ──► soft-preference check (fee/budget)
        ──► 0-100 score from documented components ──► sort ──► top N (+ "closest matches" if < N)
        ──► reasons (why) + caveats (trade-offs) + metrics + facts (numbers for grounding)
```

Properties guaranteed by tests: deterministic; scores 0-100; ranks contiguous; excluded products are never shown; an empty result always comes with an explanation; every result has reasons, caveats and metrics.

### 8.2 Credit cards (`app/products/credit_card.py`), a port of the v1 spec

**Spend allocation** (S = midpoint of the monthly spend band):

| Slice | Share of S |
|---|---|
| Online platforms (if online shopper) | 35%, split equally across chosen platforms |
| Chosen categories | 45% if online shopper, else 70%, split equally |
| UPI | yes 15% · maybe 10% · no 0% (only RuPay/UPI cards earn on it) |
| Everything else | remainder, at base rate |

**Reward with caps:** `reward = slice × rate` up to the monthly cap; spend beyond the cap earns the base rate.
**Fees:** annual fee is 0 if yearly spend ≥ waiver threshold. `net value = 12 × monthly rewards − effective annual fee`.
**Hard filters:** income band below minimum; score band below minimum; new-to-credit only for cards with no score requirement. Fee tolerance is a soft filter.

| Score component | Max | Rule |
|---|---|---|
| Value | 45 | net value ÷ best net value among passing cards |
| Fee fit | 15 | 1 − max(joining, effective annual) ÷ fee tolerance (₹5,000 if "free"/"any") |
| Reward-type fit | 15 | preference × card type table (cashback/points/travel) |
| Feature fit | 15 | UPI (≤7) + EMI (≤8, low APR ≤ 14% preferred) |
| Eligibility margin | 10 | how comfortably income and score clear the minimum |

*Worked example (golden persona "online_shopper_mid": ₹50k-1L income, 750+, ₹25-50k spend, Amazon + Flipkart, groceries + bills, fee ≤ ₹500, cashback):* #1 Lotus Grocery and Bills 76.1 (net ₹10,575/yr), #2 Nova Marketplace Plus 74.0 (net ₹10,800/yr), #3 Nova Everyday Free 70.0. Nova Marketplace Plus has the highest value but loses on reward/feature fit; that is exactly the kind of trade-off the breakdown shows.

### 8.3 Health insurance (`health_insurance.py`)

**Premium estimate:** `basePremium × (SI/5L)^0.6 × ageFactor(eldest) × familyFactor × cityFactor × PEDloading`
* ageFactor interpolates 30→1.0, 41→1.45, 51→2.2, 61→3.4, 70→4.6
* familyFactor = 1 + 0.6×(adults−1) + 0.15×children · city: metro 1.0 / tier-2 0.9 / tier-3 0.8 · PED: none 1.0 / lifestyle 1.10 / serious 1.25
* Sum insured = the smallest plan option ≥ the user's target (else the largest, with a caveat).

**Hard filters:** plan covers that family type; eldest age within entry ages; serious illness history only for plans that accept it. Budget is soft.

| Component | Max | Rule |
|---|---|---|
| Value | 25 | (SI ÷ premium) vs the best plan |
| Affordability | 10 | headroom under the budget |
| Claims | 15 | claim settlement ratio 85% → 0, 99% → full |
| Network | 10 | cashless hospitals 3,000 → 0, 12,000 → full |
| Waiting | 10 | shorter PED waiting (weighted more if the user has a PED) |
| Priorities | 20 | average fit of the user's up to 3 priorities (no co-pay, no room limit, network, short wait, restore, OPD, claim ratio) |
| Extras | 10 | maternity (if planning a baby) else restore + no-claim bonus |

### 8.4 Term life (`term_life.py`)

**Cover needed:** `income × multiple + loans − existing cover` (multiple 20/15/10/6 by age band; halved with no dependents), min ₹25 lakh, rounded up to ₹25 lakh, capped by each insurer's max income multiple.
**Premium:** `ratePerLakh × cover/1L × 1.065^(age−30) × smokerLoading × termFactor(60: 1.0, 70: 1.25, 85: 1.6) × (1 + rider costs)`.
Example: age 35, ₹15 lakh income, ₹50 lakh loan → cover ₹2.75 crore at about ₹38,000/year (realistic for India).
**Hard filters:** age ≤ max entry age; income ≥ minimum; insurer can cover till the chosen age.

| Component | Max | Rule |
|---|---|---|
| Price | 30 | cheapest premium-per-rupee-of-cover ÷ this plan's |
| Claims | 25 | CSR 95% → 0, 99.5% → full |
| Solvency | 5 | 1.5 → 0, 2.5 → full |
| Riders | 15 | share of wanted riders offered |
| Priority | 15 | lowest premium / claim settlement / flexibility (payout options, return of premium) |
| Eligibility | 10 | income and age headroom |

### 8.5 Personal loans (`personal_loan.py`)

**Risk-based rate:** `rateMin + (rateMax − rateMin) × risk`, with risk 0.1 (750+), 0.4 (700-749), 0.75 (650-699), 1.0 (<650), 0.6 (unknown).
**EMI:** `P·r·(1+r)^n / ((1+r)^n − 1)`. Total cost = interest + processing fee (capped where the lender caps it).
**Hard filters:** employment type, income, credit score, amount range and **FOIR ≤ 60%** ((existing EMIs + new EMI) ÷ income). Tenure is clamped to the lender's range, with a caveat.

| Component | Max | Rule |
|---|---|---|
| Cost | 35 | cheapest total cost ÷ this loan's |
| Fees | 10 | lower processing fee |
| Speed | 10 | disbursal ≤24 h full, ≤48 h 0.7… |
| Prepayment | 10 | lower prepayment charge and lock-in |
| Priority | 15 | the user's chosen priority |
| Eligibility | 20 | score margin + FOIR headroom |

---

## 9. Collaborative "people like you" layer

### 9.1 Why

The engines know the economics, but not what users actually prefer (trust in the brand, app quality, real approval odds). Interaction logs capture that. A marketplace that ignores what similar users choose leaves conversion on the table.

### 9.2 Method (`app/recsys/collaborative.py`)

1. **Engagement** per impression = click + 2 × application.
2. **Position-bias correction:** compare each impression with the average engagement *at that rank* (the "expected" engagement), because rank 1 gets clicked more regardless of quality.
3. **Global lift** per product = (observed + a) ÷ (expected + a), shrunk towards 1.0 (a = 8 pseudo-impressions of evidence).
4. **Segment lift** per (segment, product), shrunk towards the product's global lift. Segments: cards = income × reward preference; health = coverage × age; term = age × income; loans = score × employment.
5. **Bonus** = `COLLAB_WEIGHT × clamp((log2(lift) + 1)/2, 0, 1)`: lift 0.5 → 0 points, 1.0 → 2.5, 2.0 → 5 (max).
6. `HybridRecommender` asks the engine for top N+4 candidates, adds the bonus (shown as `community` in score parts), re-sorts (strict matches always above relaxed ones) and returns the top N. A reason "Popular with people with a profile like yours" is added when lift ≥ 1.3.

### 9.3 Validation

Because the simulator has a hidden appeal per product, we can check that the model learned it from clicks alone:

| Product | Products with logs | Spearman ρ (learned lift vs hidden appeal) |
|---|---|---|
| Credit card | 36 | **0.81** |
| Health | 29 | **0.77** |
| Personal loan | 19 | **0.75** |
| Term life | 17 | **0.54** (fewer distinct products shown, so less signal) |

Guard-rails: max 5 of 100 points; only eligible products; set `COLLAB_WEIGHT=0` to switch off.

---

## 10. RAG: retrieval-augmented question answering

### 10.1 Corpus

* **Catalog chunks (680):** each product module turns its structured fields into 5-7 short factual chunks (overview, fees/rates, eligibility, rewards/benefits, waiting, claims, riders, prepayment…). Each starts with the product name and uses Indian formatting. Because they are generated from the catalog, **they can never disagree with the engine**.
* **Knowledge-base chunks (58):** `data/knowledge_base/*.md`, one chunk per `## heading` (definitions: co-payment, FOIR, CSR, solvency ratio, restore benefit, RuPay on UPI…).

### 10.2 Retrieval (`app/rag/index.py`, `lexical.py`)

| Ranker | What it's good at | Implementation |
|---|---|---|
| **BM25** (k1 = 1.4, b = 0.75) | exact terms, rare words, product names | from scratch, Python + NumPy |
| **TF-IDF cosine** (unigrams + bigrams, sublinear tf, smoothed idf) | phrase overlap; gives an *absolute* 0-1 similarity used as the relevance gate | from scratch, NumPy |
| **Dense embeddings** (optional, `EMBEDDINGS=ollama`, `nomic-embed-text` with `search_document:` / `search_query:` prefixes) | synonyms and paraphrases | Ollama `/api/embed`, vectors cached on disk by content hash |

Tokeniser: lowercase, stop-word removal, light stemming (riders → rider), domain synonyms (copay → co payment, CSR → claim settlement ratio, petrol → fuel, CIBIL → credit score…).

**Fusion:** Reciprocal Rank Fusion, `score(d) = Σ 1/(60 + rank_r(d))`. **Gate:** keep a hit only if TF-IDF cosine ≥ 0.12 (or dense ≥ 0.55), so off-topic questions get an honest "I don't have that information".

### 10.3 Query understanding and routing (`app/rag/qa.py`)

* **Entity detection:** exact product names (longest first, no overlaps), then a fuzzy fallback: all distinctive words of a name present in the question ("Lotus Grocery Bills" → *Lotus Grocery and Bills*).
* **Product-type detection:** weighted keyword match per product (`mediclaim`, `co-pay` → health; `foreclosure`, `FOIR` → loan…).
* **Routes:** compare (≥2 products + compare/vs/or) → structured table; recommend ("which/best/suggest", no product named) → advisor; else QA.
* **Entity-filtered search:** if a product is named, only its chunks are searched and its name is removed from the query (otherwise the name matches every chunk and drowns the signal).
* **Definition boost:** "what is / explain / how does…" without a product name gives knowledge-base chunks a small RRF bonus.

### 10.4 Answer generation

* **Extractive (default):** the top chunk, plus 1-2 more if they are about the same product or nearly as relevant. Verbatim, so grounded by construction.
* **LLM (optional):** system prompt "answer ONLY from the CONTEXT, ≤ 90 words, copy numbers exactly, no promises"; then the **grounding check**; on failure or error, the extractive answer is returned and the reason is reported (`grounding: "llm rejected - ungrounded numbers: ['299']"`).

### 10.5 Grounding check (`app/rag/grounding.py`)

1. Extract every number from the answer and the sources; normalise (`1,00,000` = `100000`, `5.0%` = `5`, `₹10 lakh` = `1000000`, `2 crore` = `20000000`).
2. Fail if any answer number is not in the sources (bare integers ≤ 12 such as "3 steps" are ignored; `7%` and `Rs 5` are not).
3. **Entity-scoped:** if a sentence names exactly one product, its numbers must appear in *that product's* facts. This catches swaps between products (the v1 "2 ↔ 16 lounge visits" failure is a unit test).

### 10.6 Evaluation (`python scripts/evaluate_rag.py`)

44 questions with known answers (32 catalog, 12 knowledge base):

| Iteration | Change | Hit@1 | Hit@3 | MRR |
|---|---|---|---|---|
| 1 | BM25 + TF-IDF + RRF, entity filter | 0.773 | 0.909 | 0.837 |
| 2 | Remove product name from the query inside entity-filtered search; stronger definition boost | **0.932** | **1.000** | **0.962** |
| 2 + dense | Add `nomic-embed-text` via Ollama | 0.932 | 1.000 | 0.962 |

The 3 remaining top-1 "misses" return a closely related correct article (for example *Joining fee vs annual fee* for "What is a joining fee?"). Dense embeddings don't add accuracy on this structured corpus, which is why lexical-only is the deploy default (no model server needed). They matter more for messy user paraphrases and unstructured documents.

---

## 11. LLM strategy

| Use of LLM | Without LLM (default) | With LLM | Safety net |
|---|---|---|---|
| Free-text answer extraction | deterministic parser + clarify | parser first, LLM only if the parser fails | value must be one of the allowed options |
| Ask AI answers | extractive answer with sources | fluent answer from retrieved chunks | grounding check → extractive fallback |
| "Why this for me?" | template from engine reasons | 2-3 personalised sentences | grounding vs engine facts → template fallback |
| Ranking / eligibility / prices | engine | **never the LLM** | - |

**Providers** (`LLM_PROVIDER`): `none`; `ollama` (default model llama3.1, any pulled model works); `openai` (OpenAI-compatible: set `OPENAI_BASE_URL` for Groq `https://api.groq.com/openai/v1`, DeepSeek, xAI Grok, Together); `anthropic` (Claude, default `claude-haiku-5-5`).

**Resilience:** timeout per call (`LLM_TIMEOUT_S`, default 20 s); circuit breaker (3 consecutive failures → skip LLM for 30 s); every failure degrades to the deterministic answer, and the user never sees an error.

**Measured locally (Ollama llama3.1 8B, laptop):** 8-19 s per answer, all three test answers passed grounding. That latency is why the LLM is optional and why Render runs in deterministic mode by default (Render has no GPUs, and Ollama needs a paid instance with a disk).

**"Can we build our own LLM?"** Training a foundation model is not sensible for this use case. "Our own" in practice means *self-hosting an open-weight model* (Ollama/vLLM with Llama, Qwen, Mistral) for data control, which this design already supports. Fine-tuning becomes worthwhile only once we have thousands of real, labelled conversations.

---

## 12. Conversation design

* **Questions per product:** credit card 9-10 (platforms asked only for online shoppers), health 7-8 (the baby-planning question only for couples/families), term 10, loan 7.
* **Answers are ranges, not exact values:** faster for users, no sensitive exact income stored, and enough precision for ranking.
* **Every option has aliases** (`"swiggy"` → dining, `"Pune"` → metro, `"thyroid"` → lifestyle condition, `"lifetime free"` → free only).
* **Parser capabilities:** amounts (`40k`, `₹40,000`, `1.5 lakh`, `2 cr`) mapped to bands; credit scores (`780` → 750+); yes/no synonyms including Hinglish (`haan`, `nahi`); multi-select from free text; `back`, `start over`.
* **Mid-flow questions** are answered by RAG, then the pending question is asked again.
* **Changing an earlier answer** drops answers that no longer apply (askIf pruning).
* **Help text** on each question explains why we ask (for example "Only RuPay credit cards can be linked to UPI").

---

## 13. API reference

Interactive docs: `/docs` (Swagger UI) and `/openapi.json`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness |
| GET | `/api/ready` | readiness: catalog sizes, index stats, LLM status, collaborative stats |
| GET | `/api/products` | list product modules |
| GET | `/api/products/{type}/questionnaire` | questions and options |
| GET | `/api/products/{type}/catalog` | catalog summaries + comparison fields |
| GET | `/api/products/{type}/items/{id}` | one product: summary, raw record, its RAG chunks |
| POST | `/api/sessions` `{productType}` | start a guided session |
| GET | `/api/sessions/{id}` | current state |
| POST | `/api/sessions/{id}/answer` `{questionId, value}` | structured answer (button) |
| POST | `/api/sessions/{id}/message` `{text}` | free text (answer, question, back, restart) |
| POST | `/api/sessions/{id}/back` | undo the last answer |
| GET | `/api/sessions/{id}/results` | results for a completed session |
| POST | `/api/recommend` `{productType, answers, topN}` | **stateless** scoring (partners, mobile, batch) |
| POST | `/api/explain` `{productType, answers, productId}` | "why this for me" |
| POST | `/api/ask` `{question, productType?}` | RAG answer with route, mode, sources, grounding |
| POST | `/api/compare` `{productIds[2-4]}` | comparison table |
| GET | `/api/search?q=&productType=&k=` | raw retrieval debugger (all ranker signals) |
| POST | `/api/route` `{text}` | landing-page intent → product type |
| POST | `/api/feedback` `{sessionId, productId, helpful}` | thumbs up/down |
| GET | `/api/admin/stats` | live stats, synthetic manifest, top community lift (header `X-Admin-Token` if `ADMIN_TOKEN` is set) |
| GET | `/go/{type}/{id}?sid=` | logged, allow-listed 302 redirect to the provider |

Example: `POST /api/ask {"question":"What is the annual fee of Nova Marketplace Plus?"}` →
```json
{"route":"qa","mode":"extractive","answer":"Nova Marketplace Plus fees: joining fee Rs 499 and annual fee Rs 499. The annual fee is waived if you spend Rs 50,000 or more in a year.",
 "sources":[{"id":"nova-marketplace-plus:fees","relevance":0.41,"signals":{"bm25":…,"tfidf":…}}],"grounding":"extractive (verbatim sources)"}
```

---

## 14. Web UI and admin dashboard

* **Home:** smart intent box (`/api/route`), four product tiles, a "how it works" strip.
* **Advisor:** chat with progress bar, option chips (multi-select with Continue), free-text box, Back / Start over; results panel with answer-summary chips, rank, score ring, ₹ metrics, ✓ reasons, highlight chips, collapsible score breakdown (stacked bar per component, including `community`) and caveats, **Apply**, **Why this for me?**, 👍/👎, and a **Compare** tray (side-by-side modal).
* **Ask AI:** suggested questions, answer card with mode badge (AI verified / extractive / comparison / advisor), grounding badge, sources with RRF/BM25/TF-IDF signals.
* **Admin (`/admin`):** KPIs (sessions, completions, apply clicks, AI questions), system info (retrieval mode, chunks, vocabulary, LLM status), synthetic-data summary, live events, most-clicked products, recent questions with route/mode, top community lift per product, **RAG inspector**, **catalog browser**.
* No framework or build step: about 600 lines of HTML/CSS/JS. Accessible basics: semantic buttons, `aria-live` chat log, keyboard-usable forms, responsive down to phone width.

---

## 15. Security, privacy and compliance

| Area | Measure |
|---|---|
| Personal data | Not collected: bands instead of exact values; no name/phone/PAN/documents; question text logged truncated (120 chars) for analytics only |
| Open redirect | Redirect target comes from the catalog, never the request; host allow-list |
| Injection / XSS | Pydantic validation and length limits on every input; the UI escapes all text; LLM output treated as data |
| Prompt injection | User text only in the user turn; the LLM cannot change rankings or options; numbers are verified |
| Admin | Optional token (`ADMIN_TOKEN`) |
| Headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy`, request ID on every response |
| Secrets | Only via env vars; `.env` git-ignored; none needed for the default deployment |
| Container | Slim image, non-root user, health check |
| Financial-advice compliance | Every result carries caveats ("approval decided by the provider", "premium is an estimate"); footer disclaimer; synthetic-data badge; no guarantees in prompts |
| Auditability | Engine version on every result; excluded products with reasons (`/api/recommend` returns `excluded`); deterministic re-computation |

For production with real users: consent for any lead capture (DPDP Act 2023), IRDAI rules for insurance distribution (licensed web aggregator / corporate agent tie-ups), RBI digital lending guidelines for loan sourcing (show APR and the lender's name, which the design already does), rate limiting and WAF, and Postgres with backups.

---

## 16. Testing and quality

`python -m pytest -q` → **63 passed** (about 3 s). Lint: `ruff check` clean.

| File | What it proves |
|---|---|
| `test_core.py` | questionnaire loading for all products; askIf paths (9 vs 10 questions); dependent-answer pruning; validation (unknown option, maxSelect); stable ordering; back; amount parsing (`40k`, `1,00,000`, `1.5 lakh`, `2 crore`, `₹35000`); free-text answers; question detection |
| `test_credit_card_golden.py` | **v1 parity: 10 golden personas**, same ranking, score ±1.0, net ±₹1; determinism |
| `test_engines.py` | invariants on 150 synthetic users × 4 products (score range, rank order, never recommend excluded, explanation when empty); age/PED filters; cover-needed formula; smokers pay more; EMI textbook value; FOIR exclusion; better score → lower rate; collaborative bonus bounded; **collaborative recovers hidden appeal (ρ > 0.5)** |
| `test_rag.py` | retrieval floor (Hit@3 ≥ 0.9 on the eval set); definition answer from KB; product fact matches catalog; compare route; recommend route never ranks; off-topic → no answer; grounding rules incl. lakh/percent; **2 ↔ 16 swap caught**; fake LLM: grounded answer accepted, hallucinated ₹299 rejected, LLM down → fallback + circuit opens |
| `test_api.py` | health/ready; products/catalog; **full guided flow for all 4 products via buttons**; free-text flow with FAQ detour, clarify and back; stateless recommend + explain; 422 on missing answers; ask/compare/search/route; redirect 302 + logged; 404s; web pages served |

Plus scripted checks: `scripts/evaluate_rag.py` (retrieval metrics) and a browser walkthrough of the full health-insurance flow (typed answers, mid-flow FAQ, results, compare, admin), with no console errors.

---

## 17. Deployment and operations

### 17.1 Render (current)

* **Service type:** Web Service, **Docker** runtime, free plan (512 MB RAM; sleeps after ~15 min idle, and the first request after that takes ~30-60 s).
* **Blueprint:** `render.yaml` (Infrastructure as Code). Health check path `/api/health`.
* **Build:** `docker build` installs 6 dependencies, copies code and data, **regenerates the synthetic data** (fails the build if broken), creates a non-root user.
* **Start:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
* **Env vars:** none required. Optional: `LLM_PROVIDER` + key (for example Groq: `LLM_PROVIDER=openai`, `OPENAI_BASE_URL=https://api.groq.com/openai/v1`, `OPENAI_API_KEY=…`, `LLM_MODEL=llama-3.1-8b-instant`), `ADMIN_TOKEN`, `COLLAB_WEIGHT`.
* **Data persistence:** SQLite on the container disk is **ephemeral** on Render free (sessions/events reset on redeploy or restart). Fine for a demo; see the roadmap.
* **Live URL:** **https://finmatch-app.onrender.com** (app) · https://finmatch-app.onrender.com/admin (dashboard) · https://finmatch-app.onrender.com/docs (API). Service `finmatch-app`, region Singapore, branch `main`, root directory `finmatch`. Connected as a public Git repository, so redeploy with **Manual Deploy → Deploy latest commit** after pushing (connect GitHub or use the Blueprint for auto-deploy). The repo must stay public for Render to build it.

### 17.2 Run locally

```powershell
cd cardwise/finmatch
python -m pip install -r requirements-dev.txt
python scripts/generate_synthetic_data.py      # optional: data is committed
python -m pytest -q
python -m uvicorn app.main:app --reload --port 8000   # open http://localhost:8000
```
With your local Ollama: set `LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.1`, `EMBEDDINGS=ollama` before starting.

### 17.3 Path to AWS (the stated long-term target)

| Concern | AWS service |
|---|---|
| Container | ECS Fargate (same Docker image) behind an ALB |
| Database | RDS PostgreSQL (implement `PostgresDatabase` with the same methods); pgvector if the corpus grows |
| LLM | Bedrock (add a provider class) or a GPU EC2 running Ollama/vLLM in a private subnet |
| Secrets | Secrets Manager → env vars |
| Logs/metrics | CloudWatch (logs are already structured with request IDs) |
| Catalog updates | S3 + a scheduled job, or partner APIs → validate → reindex |

### 17.4 Operations checklist

* `/api/ready` shows catalog sizes, index mode, LLM availability, collaborative stats.
* Logs: one line per API request with method, path, status, latency and request ID; LLM calls log provider, model and latency (never the user text).
* To change weights or questions: edit the module constants or questionnaire JSON → tests → deploy.

---

## 18. How to add a new product

Example: **Car insurance** (or Debit cards, Home loans, MSME business loans, GST compliance services).

1. **Questionnaire:** create `data/questionnaires/car_insurance.json` (`productType`, `title`, `intro`, questions with options, `min/max` bands for numbers, `aliases`, optional `askIf`).
2. **Catalog:** add a `gen_car_insurance(rng)` function to `scripts/generate_synthetic_data.py` (or load a partner feed) → `data/generated/car_insurance.json` with `{"items": [...]}`.
3. **Engine:** create `app/products/car_insurance.py` subclassing `ProductModule` and implement `recommend()` (filters → economics → score → `finalize(...)`), `segment_key()`, `to_documents()` (RAG chunks), `summary()` and `compare_fields()`. Set `product_type`, `display_name`, `tagline`, `icon` and `keywords`.
4. **Register** it in `app/products/__init__.py` (`PRODUCT_CLASSES`).
5. **Knowledge base:** add `data/knowledge_base/car_insurance.md` (IDV, zero depreciation, NCB…).
6. **Tests:** the generic invariant and API-flow tests pick the product up automatically once you add it to their parameter lists; add 2-3 product-specific tests.

Automatically available after registration: the home tile, guided chat, stateless API, RAG over the new chunks, comparison, collaborative signal (once logs exist), admin catalog browser and redirect tracking. **No changes** to chat, RAG, API or UI code.

---

## 19. Failures, bugs and lessons learned

Real issues hit during the project, how each was found, and the fix. (v1 items come from the CardWise build journal and the earlier conversation.)

| # | Failure / issue | How we found it | Fix / decision | Lesson |
|---|---|---|---|---|
| F1 | v1: a small model **swapped lounge visits 2 ↔ 16** between two cards in a FAQ answer | v1 `learn/03` RAG experiment | Entity-scoped grounding check; comparison questions answered from structured data, never the LLM | Number-membership checks are not enough; scope numbers to entities |
| F2 | v1: top-k retrieval **truncated a list** (2 of 5 cards with lounges) | v1 experiment | "Which/best/list" questions are routed away from RAG | RAG is bad at exhaustive list questions; use structured queries |
| F3 | v1: **llama3.1 8B took 18.6 s** (10.9 s cold load, 7 tok/s) on the laptop | `learn/01` timing | LLM optional, deterministic default; circuit breaker | Design for the LLM being slow or absent |
| F4 | v1: **Render has no GPU**, and Ollama needs a paid instance with a disk | Platform research | v2 needs no model server; LLM via API key or local only | Check hosting constraints before choosing the AI architecture |
| F5 | v1: two services + two toolchains left integration (S3-S7) unfinished | Project state review | v2 single Python service | Fewer moving parts beat elegant splits for an MVP |
| F6 | v1: the `learn/03` script crashed with a wrong relative data path | User run | Absolute paths from `Path(__file__)` everywhere in v2 | Never depend on the current working directory |
| F7 | v1: JavaScript `Math.round` differed from Python `round` by ₹1 on halves | Golden tests | Rounding rule documented; sort on unrounded values | Golden tests catch subtle numeric drift |
| F8 | v2: **term-life premiums 10× too low** (₹3,830/yr for ₹2.75 crore cover) | Manual sanity check of engine output | Rate-per-lakh ranges corrected to ₹88-145 and data regenerated (now about ₹38k/yr) | Always eyeball synthetic numbers against market reality |
| F9 | v2: **retrieval Hit@1 only 77%**: questions naming a product returned its *overview* instead of the *fees* chunk | `evaluate_rag.py --verbose` | Remove the product name from the query inside entity-filtered search; Hit@1 rose to 93% | Measure retrieval with an eval set; the biggest wins come from query understanding, not fancier models |
| F10 | v2: definition questions ("What is a joining fee?") lost to product fee chunks | Same eval | Knowledge-base boost for definition questions without a product name | Intent-aware boosting is cheap and effective |
| F11 | v2: **comparison failed** for "Lotus Grocery Bills" (real name "Lotus Grocery **and** Bills") | Unit test `test_compare_route` | Fuzzy entity fallback (all distinctive words present) | Users never type exact names |
| F12 | v2: **grounding ignored "7%"**: small numbers were skipped to avoid false alarms on "3 steps" | Unit test `test_grounding_rules` | Skip only bare small integers; amounts with ₹/Rs or % are always checked | Percentages are the most important numbers in finance |
| F13 | v2: impressions logged every time results were fetched, inflating analytics | Code review | Log impressions only on the transition to complete | Analytics events need clear "once" semantics |
| F14 | v2: `/api/recommend` failed when answers arrived in a different order (askIf for `platforms` was not yet satisfied) | Code review | Submit answers in questionnaire order | Order-dependent validation must be made order-independent at API boundaries |
| F15 | v2: lint warning B023 (closure over loop variables in the KB loader) | `ruff` | Refactored into a pure helper | Run a linter; it finds real hazards |
| F16 | v2: dense embeddings added **no** accuracy on this corpus | Eval with `EMBEDDINGS=ollama` | Lexical hybrid is the default; dense stays optional | Don't add infrastructure without evidence it helps |

---

## 20. Known limitations and roadmap

**Limitations (honest list)**

1. All data is synthetic; numbers are realistic in range but not real offers.
2. Premium/rate models are simplified heuristics (real insurers price on many more factors and underwriting).
3. SQLite on Render free is ephemeral; one instance only.
4. Render free sleeps when idle (cold start ~30-60 s).
5. Knowledge base is small (58 articles) and English only.
6. Collaborative model is validated on simulated behaviour; real users will differ.
7. No user accounts, lead capture or partner integrations yet.
8. LLM answers on CPU are slow (8-19 s); use a hosted API (for example Groq) for real-time fluency.

**Roadmap**

| Phase | Items |
|---|---|
| Next (1-2 weeks) | Postgres storage; admin auth; rate limiting; real partner catalog for one product; Hindi questions/answers; analytics dashboard by funnel step |
| Product expansion | Debit cards, car/bike insurance, home loans, MSME business loans, GST/ITR compliance services (the brief's list) as new modules |
| Intelligence | A/B test the collaborative weight; learning-to-rank on real conversions (keeping hard filters); query logs → expand KB; LLM-based query rewriting for messy questions; streaming answers |
| Platform | React Native app and Next.js site on the same API; lead capture with consent; partner/affiliate tracking; AWS migration (section 17.3) |

---

## 21. Anticipated questions

**Product and business**

1. **How is this different from Paisabazaar / BankBazaar?** Same marketplace shape (compare, recommend, apply) plus a transparent score breakdown, a conversational advisor that accepts natural language, and a grounded AI assistant. The architecture lets us add product categories quickly.
2. **How do we make money?** Through the apply redirect: affiliate/lead fees per approved card, policy or loan. Every click is already logged per product and session for attribution.
3. **Why should users trust the ranking?** It is deterministic, explained (score parts, reasons, caveats), never ranks ineligible products, and is identical for identical answers. Partners cannot buy rank in this design; if sponsored placement is added, it must be labelled separately.
4. **Why only 7-10 questions?** Enough signal for a good ranking while keeping completion high. Ranges instead of exact numbers make it fast and private.

**AI and RAG**

5. **Where exactly is AI used?** (1) Understanding free-text answers when the rule parser can't, (2) answering questions (RAG), (3) writing the "why this product" paragraph. Not for ranking, prices or eligibility.
6. **Why not let ChatGPT/Claude recommend directly?** LLMs are not reliable at multi-constraint numeric optimisation, can invent fees, and give different answers each time. In finance that is a compliance and trust risk.
7. **What is RAG here?** Retrieve the most relevant facts (product chunks and knowledge-base articles) with a hybrid search engine, then answer only from them, with sources shown.
8. **How do you prevent hallucinations?** Answers are extractive by default (copied from sources). If an LLM is used, every number it writes is checked against the sources and against the specific product it names; failures fall back to the extractive answer.
9. **Why no vector database / LangChain?** 738 chunks fit in memory; BM25 + TF-IDF hits 93% top-1 and 100% top-3. A vector DB and framework would add cost and opacity without measurable gain. Dense embeddings are supported and can be enabled by one env var.
10. **How do you measure RAG quality?** A labelled eval set (44 questions) → Hit@1, Hit@3, MRR, run by `scripts/evaluate_rag.py` and enforced in tests.
11. **What if the question isn't covered?** The relevance gate detects it and the assistant says it doesn't have the information instead of guessing.
12. **Which LLM do you use?** Any. `none` by default; Ollama (self-hosted) locally; OpenAI-compatible (OpenAI, Groq, DeepSeek, Grok) or Claude via an API key. Switching is a config change.
13. **Can we build our own LLM?** Not a foundation model; that is unnecessary for this use case. We self-host open-weight models (Ollama) for data control and can fine-tune later with real conversation data.

**Recommendation system**

14. **Is this "machine learning"?** It's a hybrid recommender: a knowledge-based engine (rules + economics, which is what you need with no data and strict eligibility) plus a collaborative component learned from interaction logs. The collaborative part is statistical learning with bias correction and shrinkage, validated against ground truth.
15. **How does it handle cold start?** The engine needs no history, so new users and new products work from day one; the collaborative bonus defaults to neutral for unseen products.
16. **Why cap the collaborative bonus at 5 points?** So popularity can break ties between economically similar products but never override value, fees or eligibility (and to limit popularity feedback loops).
17. **How were the weights chosen?** Product heuristics documented in each module (value matters most; then fees/claims/cost; then preferences). They're constants in one place and easy to tune with A/B tests later.

**Data**

18. **Why synthetic data?** No licensed real data feed; scraping is legally and factually risky; synthetic data is reproducible, safe to demo, and lets us plant ground truth to validate models.
19. **How realistic is it?** Parameters come from Indian market ranges (fees, rates, claim ratios, premiums), with consistency rules (RuPay ⇔ UPI, senior plans ⇔ co-pay). It is labelled as sample data everywhere.
20. **How would real data plug in?** Replace the generator with a partner feed producing the same JSON schema; everything else is unchanged. Validate on ingest and re-run the tests.

**Engineering**

21. **Why Python only? Wasn't the backend supposed to be Node?** v1 was Node + Python. For this phase the team prefers Python, and one service halves the integration and deploy work. The HTTP API is language-neutral; Next.js/React Native clients can call it, and a Node gateway can sit in front if company standards require it.
22. **How does it scale?** Stateless request handling; the only state is in the DB. Move SQLite → Postgres and run N containers behind a load balancer. The engine is O(products), so microseconds per product.
23. **What happens if the LLM provider is down?** Nothing visible: the circuit breaker opens and answers come from the deterministic path.
24. **How do you deploy?** Docker image on Render from a Blueprint (`render.yaml`); the same image runs on AWS ECS.
25. **How is it tested?** 63 automated tests including v1 golden parity, invariants over synthetic users, RAG quality floor, grounding regression for known LLM failures, and full API flows for all products.

**Risk and compliance**

26. **Is this financial advice?** No. It is an estimate-based comparison tool with explicit caveats; approval and final terms rest with the provider. In production, insurance distribution needs IRDAI-compliant arrangements, and loan sourcing must follow RBI digital lending guidelines.
27. **What personal data do you store?** Answer bands per session and anonymous events. No identifiers. Question text is truncated in logs.

---

## 22. Glossary

| Term | Meaning |
|---|---|
| **RAG** | Retrieval-Augmented Generation: fetch relevant documents first, then answer only from them |
| **Chunk** | A small, self-contained piece of text indexed for retrieval (here one concept, 1-3 sentences) |
| **BM25** | Classic keyword ranking function used by search engines |
| **TF-IDF** | Term frequency × inverse document frequency: word-importance vectors compared with cosine similarity |
| **Dense embedding** | A neural vector representation of text capturing meaning (here `nomic-embed-text`, 768 dimensions) |
| **RRF** | Reciprocal Rank Fusion: merge rankings by summing 1/(60 + rank) |
| **Hit@k / MRR** | Share of questions with the right chunk in the top k / mean of 1/rank of the right chunk |
| **Grounding** | Verifying that generated text is supported by the sources |
| **Circuit breaker** | Stops calling a failing dependency for a cool-down period |
| **Lift** | Observed engagement ÷ expected engagement (1.0 = average) |
| **Position bias** | Users click higher-ranked items more, regardless of quality |
| **Shrinkage** | Pulling noisy small-sample estimates towards a prior |
| **FOIR** | Fixed Obligation to Income Ratio: EMIs ÷ income |
| **CSR** | Claim Settlement Ratio: claims paid ÷ claims received |
| **PED** | Pre-existing disease |
| **Co-pay** | Share of each health claim the policyholder pays |
| **Sum insured / assured** | Maximum payout of a health policy / payout of a life policy |
| **Solvency ratio** | Insurer's available capital ÷ required capital (regulatory minimum 1.5) |
| **EMI** | Equated monthly instalment |
| **askIf** | Condition that decides whether a question is asked (for example platforms only for online shoppers) |

---

## 23. Command cheat sheet

```powershell
# from cardwise/finmatch
python -m pip install -r requirements-dev.txt          # install
python scripts/generate_synthetic_data.py              # regenerate all synthetic data (seed 42)
python scripts/generate_synthetic_data.py --seed 7 --users 3000   # a different synthetic world
python scripts/evaluate_rag.py --verbose               # retrieval metrics + misses
python -m pytest -q                                    # 63 tests
python -m ruff check app scripts tests                 # lint
python -m uvicorn app.main:app --reload --port 8000    # run: http://localhost:8000, /admin, /docs
docker build -t finmatch . ; docker run -p 8000:8000 finmatch   # container
```
