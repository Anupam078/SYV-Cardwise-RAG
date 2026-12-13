# FinMatch (formerly CardWise): financial product recommendation + RAG assistant

FinMatch is a Paisabazaar-style financial marketplace core built in **Python**. A user answers 7-10 plain-language questions and gets the **top 3 credit cards, health insurance plans, term life plans or personal loans** for their profile. Each result shows rupee estimates, a transparent score breakdown, reasons and caveats, and an Apply button. An **Ask AI** assistant answers questions such as "what is a co-payment?" or "compare card A vs card B" from the product catalog and a knowledge base, and shows its sources.

> **Live demo:** https://finmatch-app.onrender.com · Admin dashboard: [/admin](https://finmatch-app.onrender.com/admin) · API docs: [/docs](https://finmatch-app.onrender.com/docs)
> The site runs on Render's free plan, so the first visit after about 15 idle minutes takes up to a minute to wake up.
> **All products, brands and numbers are synthetic (fictional).** This is a demo, not financial advice.

**Full documentation for presenting and understanding the project:** [finmatch/docs/MASTER_GUIDE.md](finmatch/docs/MASTER_GUIDE.md). It covers architecture, 27 design decisions, flows, formulas, failures and lessons, and anticipated meeting questions.

---

## Contents

1. [What's in this repository](#1-whats-in-this-repository)
2. [Quick start](#2-quick-start)
3. [How it works](#3-how-it-works)
4. [Products and how they are ranked](#4-products-and-how-they-are-ranked)
5. [The AI part: RAG and optional LLMs](#5-the-ai-part-rag-and-optional-llms)
6. [Synthetic data](#6-synthetic-data)
7. [API](#7-api)
8. [Testing and quality](#8-testing-and-quality)
9. [Deployment (Render)](#9-deployment-render)
10. [Adding a new product](#10-adding-a-new-product)
11. [Tech stack and key decisions](#11-tech-stack-and-key-decisions)
12. [Project history and the CardWise v1 folders](#12-project-history-and-the-cardwise-v1-folders)
13. [Limitations and roadmap](#13-limitations-and-roadmap)

---

## 1. What's in this repository

```
.
├── finmatch/                 ★ THE CURRENT PROJECT (v2, Python): everything that is deployed
│   ├── app/                  FastAPI service: engines, recommender, RAG, chat, web UI
│   ├── data/                 questionnaires, knowledge base, synthetic data
│   ├── scripts/              synthetic data generator, RAG evaluation
│   ├── tests/                63 automated tests
│   ├── docs/MASTER_GUIDE.md  the complete project guide
│   └── Dockerfile, render.yaml, requirements*.txt
│
├── apps/ packages/ services/ contracts/   CardWise v1 (Node.js API + Next.js web + Python AI service)
├── data/                     CardWise v1 seed cards, questionnaire, golden personas, glossary
├── docs/                     CardWise v1 design documents (PRD, architecture, engine spec, LLM/RAG design…)
├── IMPLEMENTATION.md         CardWise v1 build journal and decision log
└── PROMPTS.md                prompts used while building v1
```

**Use `finmatch/`.** The v1 folders are kept as reference: FinMatch re-uses v1's credit-card questionnaire, engine formulas and 12 seed cards, and its tests prove the same results (10/10 golden personas).

---

## 2. Quick start

Requirements: **Python 3.12+** (developed on 3.13). No Node, database server or GPU needed.

```powershell
cd finmatch
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 (app), http://localhost:8000/admin (dashboard) and http://localhost:8000/docs (API).

**Optional AI modes** (the app works fully without them):

```powershell
# Local model with Ollama (ollama pull llama3.1 ; ollama pull nomic-embed-text)
$env:LLM_PROVIDER='ollama'; $env:LLM_MODEL='llama3.1'; $env:EMBEDDINGS='ollama'

# Any OpenAI-compatible API (OpenAI, Groq, DeepSeek, xAI Grok)
$env:LLM_PROVIDER='openai'; $env:OPENAI_BASE_URL='https://api.groq.com/openai/v1'; $env:OPENAI_API_KEY='...'; $env:LLM_MODEL='llama-3.1-8b-instant'

# Claude
$env:LLM_PROVIDER='anthropic'; $env:ANTHROPIC_API_KEY='...'
```

All settings are listed in [`finmatch/.env.example`](finmatch/.env.example).

Docker:

```powershell
cd finmatch
docker build -t finmatch .
docker run -p 8000:8000 finmatch
```

---

## 3. How it works

**Core principle: deterministic core, AI at the edges.** Eligibility, prices, rupee estimates and ranking are plain, tested Python. AI is optional and only (a) understands free-text answers, (b) answers questions and (c) writes explanations. Every number an AI writes is checked against the data before a user sees it.

```mermaid
flowchart LR
    U[Browser / mobile app / partner] -->|JSON API| API[FastAPI]
    API --> CHAT[Chat orchestrator]
    API --> QA[Ask AI: router + RAG]
    CHAT --> QN[Questionnaire state machine + free-text parser]
    CHAT --> REC[Hybrid recommender]
    REC --> ENG[Product engines: card · health · term · loan]
    REC --> COL[Collaborative 'people like you' signal]
    QA --> IDX[Hybrid search: BM25 + TF-IDF + optional embeddings]
    QA --> LLM[Optional LLM: Ollama / OpenAI-compatible / Claude]
    ENG --> CAT[(Synthetic catalogs)]
    IDX --> CAT
    IDX --> KB[(Knowledge base)]
    API --> DB[(SQLite: sessions, events)]
```

**User journey**

1. **Home:** type a need ("health cover for my parents") or pick a product.
2. **Advisor chat:** 7-10 questions, answered by clicking or typing ("I earn 80k", "Pune", "my wife has thyroid", "back"). Questions asked mid-flow are answered, then the advisor returns to the pending question.
3. **Results:** top 3 with a score out of 100, ₹ metrics, reasons, caveats, score breakdown, Apply (a tracked redirect), "Why this for me?", compare, and 👍/👎.
4. **Ask AI:** definitions and product facts (with sources), comparison tables, or a hand-off to the advisor for "which is best for me?".
5. **Admin:** sessions, completions, apply clicks, recent questions, community lift per product, a search inspector and a catalog browser.

**Code map** (`finmatch/app/`)

| Folder / file | Responsibility |
|---|---|
| `core/questionnaire.py` | Config-driven question flow: conditional questions (`askIf`), validation, back, pruning answers that no longer apply |
| `core/parser.py` | Deterministic free-text understanding: "40k", "1.5 lakh", "2 crore", aliases, yes/no, back/restart |
| `core/product.py` | The `ProductModule` plug-in contract every product implements |
| `products/*.py` | One engine per product: filters, pricing, scoring, reasons, and its searchable text chunks |
| `recsys/` | Collaborative signal learned from interaction logs, plus the hybrid re-ranker |
| `rag/` | Tokeniser, BM25, TF-IDF, rank fusion, query routing, answers, grounding check |
| `llm/providers.py` | LLM providers with timeouts and a circuit breaker |
| `services/chat.py` | Conversation orchestration |
| `storage/db.py` | SQLite sessions and analytics events |
| `main.py` | REST API, redirect, security headers, static UI |
| `web/` | Single-page app and admin dashboard (plain HTML/CSS/JS, no build step) |

---

## 4. Products and how they are ranked

| Product | Catalog | Questions | Hard filters (never relaxed) | What the score rewards |
|---|---|---|---|---|
| Credit cards | 40 | 9-10 | income, credit score, new-to-credit | net yearly value in ₹ (rewards − fees, with caps), fee fit, reward type, UPI/EMI features, eligibility margin |
| Health insurance | 30 | 7-8 | family type covered, entry age, serious illness acceptance | cover per rupee, affordability, claim settlement ratio, hospital network, waiting periods, user priorities, extras |
| Term life | 24 | 10 | age, income, cover-till age | price per rupee of cover, claim settlement, solvency, riders, user priority |
| Personal loans | 20 | 7 | employment, income, credit score, amount, EMI affordability (FOIR ≤ 60%) | total cost (interest + fees), processing fee, disbursal speed, prepayment terms, eligibility headroom |

Each engine runs **filters → ₹ estimate → 0-100 score → top 3**. If fewer than 3 products pass, soft preferences such as the fee budget are relaxed and the extra results are labelled as closest matches. Eligibility is never relaxed. A small **"people like you" bonus** (at most 5 of 100 points, learned from interaction logs with position-bias correction) can reorder eligible products; it never adds ineligible ones. Formulas and worked examples are in the master guide, sections 8 and 9.

---

## 5. The AI part: RAG and optional LLMs

* **Corpus:** 738 chunks: 680 generated from catalog fields (one fact group per chunk, so they always match the engine) and 58 knowledge-base articles.
* **Retrieval:** BM25 + TF-IDF built from scratch with NumPy, plus optional dense embeddings (`nomic-embed-text` via Ollama), merged with Reciprocal Rank Fusion. A relevance gate makes "I don't know" possible.
* **Query understanding:** product-name detection (exact and fuzzy), routing (compare → table from the catalog; "which is best" → advisor; otherwise QA), and a boost for knowledge-base articles on definition questions.
* **Answers:** extractive (quoted sources) by default. With an LLM configured, the LLM writes the answer, and a **grounding check** verifies every number (unit-aware: lakh, crore, %) and checks that it belongs to the product named in the sentence. Answers that fail fall back to the extractive version.
* **Measured quality** (44-question eval set, `python scripts/evaluate_rag.py`): **Hit@1 93%, Hit@3 100%, MRR 0.96**.
* **LLM providers:** `none` (default), `ollama`, `openai` (any OpenAI-compatible API) and `anthropic`, switched with one environment variable. The LLM never ranks products.

---

## 6. Synthetic data

Generated by `finmatch/scripts/generate_synthetic_data.py` (seed 42; the same seed gives identical files):

* **114 products** built from realistic Indian-market archetypes (fees, rates, claim ratios, premiums), with consistency rules (for example, only RuPay cards earn on UPI, and senior plans have co-pay).
* **6,000 synthetic users** who walk the real questionnaires, and **~22,500 simulated interactions** (impressions, clicks, applications) based on a hidden "appeal" score per product. The collaborative model recovers that hidden appeal from clicks alone (Spearman 0.54-0.81), which validates the learning approach before real traffic exists.
* **44 labelled questions** for retrieval evaluation.

To create a different synthetic world: `python scripts/generate_synthetic_data.py --seed 7 --users 3000`.

---

## 7. API

Interactive docs at `/docs`. Main endpoints:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/products` | Available products |
| POST | `/api/sessions` | Start a guided session `{productType}` |
| POST | `/api/sessions/{id}/answer` · `/message` · `/back` | Answer by button, by free text, or go back |
| GET | `/api/sessions/{id}/results` | Top recommendations |
| POST | `/api/recommend` | Stateless scoring from a full answer set (for apps and partners) |
| POST | `/api/ask` | Ask AI (route, answer, sources, grounding) |
| POST | `/api/compare` | Side-by-side comparison of 2-4 products |
| GET | `/api/search` | Raw retrieval with per-ranker signals |
| GET | `/go/{type}/{id}` | Logged, allow-listed redirect to the provider |
| GET | `/api/admin/stats` | Analytics (protected when `ADMIN_TOKEN` is set) |

---

## 8. Testing and quality

```powershell
cd finmatch
python -m pytest -q                       # 63 tests
python -m ruff check app scripts tests    # lint
python scripts/evaluate_rag.py --verbose  # retrieval metrics
```

The suite covers questionnaire logic and parsing, **v1 golden-persona parity** for credit cards, engine invariants over hundreds of synthetic users for all products, collaborative-model recovery, a retrieval quality floor, grounding regressions (including a known LLM failure where lounge visits for two cards were swapped, 2 ↔ 16), LLM fallback and circuit breaker, and full API flows for every product.

---

## 9. Deployment (Render)

* **Live:** https://finmatch-app.onrender.com: a Docker web service on the free plan, Singapore region, service `finmatch-app`, deployed from the **`main`** branch with root directory `finmatch`.
* **Redeploying:** the service is connected to the repo as a *public Git repository*, so Render does **not** redeploy automatically on push. After pushing to `main`, open the service in the Render dashboard and click **Manual Deploy → Deploy latest commit**. To get automatic deploys, connect GitHub to Render (Git Provider) and recreate the service from it, or use the [`finmatch/render.yaml`](finmatch/render.yaml) Blueprint.
* The repo must stay **public** for this setup; if it is made private, Render can no longer build it (the running site keeps working).
* Health check: `/api/health`. Readiness and stats: `/api/ready`.
* **No environment variables are required.** Optional: `LLM_PROVIDER` and an API key for AI-written answers, `ADMIN_TOKEN` to lock the admin page, `COLLAB_WEIGHT`.
* Free-plan caveats: the service sleeps when idle, and SQLite data (sessions, events) resets on restart or redeploy.
* [`finmatch/render.yaml`](finmatch/render.yaml) holds the same settings as a Blueprint (which also enables auto-deploy). The master guide (section 17) describes the path to AWS (ECS + RDS Postgres).

---

## 10. Adding a new product

For example car insurance, debit cards, home loans, MSME loans or GST services:

1. `finmatch/data/questionnaires/<product>.json`: questions, options, aliases, conditions.
2. Catalog: a generator function in `scripts/generate_synthetic_data.py` or a partner feed → `data/generated/<product>.json`.
3. `finmatch/app/products/<product>.py`: subclass `ProductModule` (filters, pricing, score, reasons, text chunks).
4. Register it in `finmatch/app/products/__init__.py`.
5. Add knowledge-base articles in `data/knowledge_base/<product>.md`, and add the product to the parameterised tests.

The home tile, chat, API, RAG, comparison, collaborative signal, admin and redirect tracking then work for it with **no other code changes**.

---

## 11. Tech stack and key decisions

| Area | Choice | Why |
|---|---|---|
| Language / API | Python 3.13 + FastAPI + Pydantic | Team's preferred stack, best AI ecosystem, automatic OpenAPI docs |
| Ranking | Deterministic rules + economics, plus a bounded collaborative bonus | Auditable and reproducible (finance); works with no history (cold start) |
| Retrieval | Hand-built BM25 + TF-IDF (+ optional dense), RRF | Small corpus, explainable, no heavy dependencies; measured 93% / 100% |
| LLM | Optional, provider-agnostic, grounding-checked | Zero cost by default; no vendor lock-in; no hallucinated numbers |
| Storage | SQLite behind a class | Zero setup; Postgres is a drop-in change later |
| Frontend | Plain HTML/CSS/JS served by the API | One deploy, no build step; the API stays the contract for future Next.js / React Native apps |
| Deploy | Docker on Render | Same image locally, on Render and on AWS |

All 27 decisions, with the alternatives considered, are in the master guide, section 6.

---

## 12. Project history and the CardWise v1 folders

**CardWise v1** (Dec 2026) was a credit-card-only recommender: a Node.js + Fastify API (`apps/api`), a Next.js web app (`apps/web`), shared TypeScript packages (`packages/shared`), a Python FastAPI AI service (`services/ai`), AI contracts (`contracts/ai`), and design docs in `docs/` (PRD, architecture, engine spec, LLM/RAG design, deployment, build plan). Its journal and decision log are in `IMPLEMENTATION.md`.

FinMatch v2 rebuilt it as **one Python service** covering **four products** with synthetic data, a collaborative layer, hybrid RAG and a deployment. The reasons and lessons (including v1's LLM latency and number-swap issues) are in master guide sections 3 and 19.

<details>
<summary>Running CardWise v1 (legacy)</summary>

1. Install Node.js 24, pnpm 10, Python 3.13 and uv.
2. `corepack pnpm install`
3. `uv sync --project services/ai --all-groups`
4. API: `corepack pnpm dev:api` · AI service: `uv run --project services/ai python -m cardwise_ai` · Web: `corepack pnpm dev:web`

Rapid terminal demo: in one terminal run `$env:AI_ENABLED = 'false'; corepack pnpm dev:api`, and in another run `corepack pnpm demo:terminal`. See `IMPLEMENTATION.md` for endpoints and verification commands.
</details>

---

## 13. Limitations and roadmap

**Limitations:** synthetic data only; simplified premium and rate models; SQLite on Render free resets on restart; no user accounts or lead capture; English only; LLM answers on CPU are slow (8-19 s), so the deployed default is no LLM.

**Next steps:** Postgres and admin auth → real partner catalogs → more products (debit cards, motor insurance, home and MSME loans, compliance services) → A/B testing and learning-to-rank on real conversions → Hindi support → Next.js / React Native clients on the same API → AWS.

---

*Recommendations are estimates for comparison only, not financial advice. Final terms and approval are decided by the provider. All data in this repository is synthetic.*
