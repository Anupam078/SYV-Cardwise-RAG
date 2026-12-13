# FinMatch: financial product recommendation engine + RAG assistant

A Paisabazaar-style marketplace core in **Python**: a guided advisor recommends the best **credit cards, health insurance, term life insurance and personal loans**, and a grounded **Ask AI** assistant answers questions with sources. All data is **synthetic** (fictional brands and offers).

- **Deterministic core, AI at the edges:** eligibility, ₹ estimates and ranking are tested code; the LLM (optional) only parses, explains and answers, and every number it writes is verified.
- **Hybrid recommender:** per-product rules + economics engine, plus a bounded collaborative "people like you" signal learned from interaction logs.
- **Hand-built hybrid RAG:** BM25 + TF-IDF (+ optional dense embeddings), Reciprocal Rank Fusion, entity-aware routing, grounding checks. Hit@1 93%, Hit@3 100%.
- **Pluggable:** add a product with one questionnaire JSON + one engine class.
- **Runs anywhere:** no LLM needed; or Ollama, any OpenAI-compatible API (OpenAI, Groq, DeepSeek, Grok) or Claude via env vars.

**Full documentation: [docs/MASTER_GUIDE.md](docs/MASTER_GUIDE.md)** (architecture, decisions, flows, formulas, failures, meeting Q&A).

## Live demo
**https://finmatch-cb5t.onrender.com** (Render free plan: the first visit after ~15 min idle takes 30-60 s to wake up)
Pages: `/` (app) · `/admin` (dashboard, RAG inspector) · `/docs` (API).

## Quick start (PowerShell)
```powershell
cd finmatch
python -m pip install -r requirements-dev.txt
python -m pytest -q                                   # 63 tests
python -m uvicorn app.main:app --reload --port 8000   # http://localhost:8000
```
Optional local AI: `$env:LLM_PROVIDER='ollama'; $env:LLM_MODEL='llama3.1'; $env:EMBEDDINGS='ollama'` before starting.

## Useful scripts
| Command | What it does |
|---|---|
| `python scripts/generate_synthetic_data.py` | Regenerates catalogs, users, interactions, eval set (seed 42) |
| `python scripts/evaluate_rag.py --verbose` | Retrieval Hit@1 / Hit@3 / MRR and misses |

## Layout
`app/core` questionnaire + parser + plug-in contract · `app/products` 4 engines · `app/recsys` collaborative + hybrid · `app/rag` retrieval, QA, grounding · `app/llm` providers · `app/services/chat.py` orchestrator · `app/main.py` API · `app/web` UI · `data/` questionnaires, knowledge base, synthetic data · `tests/`.

*Recommendations are estimates, not financial advice. All products and numbers are synthetic.*
