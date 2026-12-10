# CardWise — Implementation Record

> **Purpose:** a living record of *what was built, why, and how it works*, written for someone new to RAG. The coding agent updates this file after every stage (see `.github/copilot-instructions.md`). Read sections 1–3 for the big picture, 4 for decisions, 5 for the build story, 6–10 for operation.
> Status legend: ⬜ not started · 🟨 in progress · ✅ done.  Last updated: <!-- AGENT: date/time -->

## 1. What this project is
CardWise is a chatbot that asks 9–10 short questions (income, spend, shopping habits, fee comfort…) and recommends the best-fit credit cards, with an estimated yearly ₹ benefit, reasons, caveats, an AI-written explanation, FAQ answers and an "Apply" link. **All card data is fictional sample data.**
It exists to demonstrate a *reliable* AI recommender: the numbers and ranking come from plain code; the AI only talks and explains, and only from facts it is given.

## 2. Architecture at a glance
```mermaid
flowchart LR
  B[Browser - Next.js static site] -->|HTTPS REST + SSE| API[Node API - Fastify - public]
  API -->|internal HTTP + token| AI[Python AI service - FastAPI - private]
  AI --> OL[Ollama - chat + embeddings]
  API --- DATA[(data/*.json - cards, questions, glossary)]
  AI --- DATA
```
| Piece | Language | Job | Must it be up? |
|---|---|---|---|
| Web | Next.js (static export) | Chat UI only. No business logic. | yes |
| Node API | TypeScript / Fastify | Question flow, eligibility, scoring, ranking, ₹ estimates, sessions, redirects. Calls the AI service when helpful. | yes |
| AI service | Python / FastAPI | Turns free text into answers, answers FAQs from retrieved text (RAG), streams grounded explanations. | **no** — if it is down the product still works |
| Ollama | — | Runs the language model and the embedding model locally/on a server. | no |
**Today there is no database** (demo profile): cards are read from JSON, sessions live in memory, the vector index is built in memory. Each is behind an interface so Postgres/pgvector can replace it (see `docs/09` §7).

## 3. How one conversation flows (plain English)
<!-- AGENT: keep this accurate; expand with real endpoint names and file paths once built -->
1. The page calls `POST /v1/sessions`; the API creates a session and returns question 1 with answer buttons.
2. The user clicks a button (or types). A click is validated against the allowed options. **Typed text** is first parsed by simple rules ("60k" → the 50k–1L band). Only if that fails does the API ask the AI service to extract the answer; if the AI is unsure or down, the buttons are shown again.
3. The API moves through the 9–10 questions defined in `data/questionnaire.json` (a state machine; the AI can never add, skip or reorder questions).
4. When complete, the **recommendation engine** (pure TypeScript) filters out cards the user is not eligible for, estimates yearly rewards per card, scores them, and returns the top 3 *instantly* with templated reasons.
5. For each card the page opens a stream to `/explanation`. The API passes the engine's facts to the AI service, which retrieves the card's text chunks, asks the model for 2–3 sentences, and **checks every sentence's numbers against the facts before sending it**. If anything doesn't check out or is slow, the page shows the template explanation instead.
6. If the user asks a FAQ (e.g. "what is a fee waiver?"), the AI service finds the most relevant chunks (**RAG: retrieve, then generate from only that text**) and answers with sources. "Which card is best…?" questions are intentionally *not* answered by the AI (they get a pointer to the questionnaire).
7. "Apply" goes through `/v1/redirect/:cardId`, which logs the click and redirects to the issuer URL.

## 3b. Concepts used (glossary)
- **Embedding:** a list of numbers representing the meaning of a text; similar meanings → similar numbers.
- **Cosine similarity:** how alike two embeddings are (about 0.4–0.5 unrelated, 0.7+ close, in our model).
- **Chunk:** a small piece of card information (fees, rewards, eligibility…) stored with its embedding.
- **RAG:** find the most relevant chunks first, then make the model answer *using only them*.
- **Grounding check:** code that verifies the model's numbers exist in the supplied facts (and belong to the right card).
- **Structured output:** forcing the model to answer in a JSON shape we can validate.
- **SSE:** a one-way stream from server to browser, used to show the explanation as it arrives.
- **Circuit breaker:** after repeated failures stop calling the AI for a while and use fallbacks.

## 4. Decision log
| ID | Date | Decision | Why | Alternatives rejected | Status |
|---|---|---|---|---|---|
| D-001 | 2026-12-10 | **Deterministic core, LLM at the edges** | Ranking and money numbers must be reproducible and auditable; small CPU models hallucinate | LLM agent picks cards; LLM-generated questions | Accepted |
| D-002 | 2026-12-10 | **Hybrid: Node product API + Python AI service** | Node is the company backend (web, mobile, admin share it); Python has the best AI ecosystem and is what the developer wants to learn | All-Node; all-Python | Accepted |
| D-003 | 2026-12-10 | **FastAPI + Pydantic v2; hand-written RAG (no LangChain/LlamaIndex)** | Tiny corpus (~90 chunks), need full control of checks/timeouts, and the code teaches how RAG works | LangChain, LlamaIndex, Haystack | Accepted (revisit if PDFs/many docs) |
| D-004 | 2026-12-10 | **Ollama, accessed only from the AI service**; deploy model `qwen2.5:3b-instruct`; embeddings `nomic-embed-text` | Brief requires Ollama. Measured on the dev laptop: llama3.1 8B ≈ 7.7 tok/s (58%/42% CPU/GPU split, 10.9 s cold load) vs phi3 3.8B ≈ 21 tok/s. Render has no GPU, so small models only | llama3.1 8B (too slow), hosted LLM APIs (against brief) | Accepted; confirm by eval |
| D-005 | 2026-12-10 | **Embedding prefixes + retrieval cutoffs** (`search_document:`/`search_query:`; abs ≥ 0.55; relative ≤ 0.12 below best; ≤ 2 chunks/card unfiltered) | Experiments: real queries scored 0.60–0.73, off-topic 0.50, in-domain noise 0.66–0.8 | Single fixed threshold 0.45 | Accepted; tune with eval |
| D-006 | 2026-12-10 | **FAQ limited to definitions and single-card facts; "which/best/compare" → canned pointer** | Experiment: top-k truncated the lounge list (2 of 5 cards) and phi3 swapped 2 ↔ 16 visits between cards | Let the LLM answer list questions | Accepted |
| D-007 | 2026-12-10 | **Grounding check = number membership + entity-scoped** | Plain membership would have passed the swapped answer | Membership only | Accepted |
| D-008 | 2026-12-10 | **Demo profile: no database** (JSON catalogue, in-memory sessions, in-memory vector index behind interfaces) | Deploy-tonight deadline; fewer moving parts | Postgres + pgvector + Drizzle now | Accepted for demo; restore later |
| D-009 | 2026-12-10 | **Next.js static export on Render Static Site** | Free, no cold start, nothing to operate | Next.js SSR service | Accepted |
| D-010 | 2026-12-10 | **Sessions in memory, single API instance** | No DB tonight | Client-held state; Redis | Accepted for demo |
| D-011 | 2026-12-10 | **Render topology + LLM Plans A/B/C** (Ollama on Render / laptop tunnel / AI off) | Render CPU-only and Ollama needs a paid plan with a disk; deterministic product deploys first | Ollama on free tier (not possible) | Accepted |
| D-012 | 2026-12-10 | **Fictional sample card data** | Avoid presenting invented rates as real offers | Real cards (can't verify) | Accepted |
| D-013 | 2026-12-10 | **Questionnaire = 10 questions; engine weights per docs/04; Python prototype is the test oracle** | Covers the discussion document's topics; "Limit" is covered by income + score + spend | Separate "desired limit" question | Accepted |
| D-014 | 2026-12-10 | **Python 3.13** | Matches the developer machine | 3.12 | Accepted |
<!-- AGENT: append D-015+ here for every decision you make; include why and alternatives -->

## 5. Build journal
Each entry: **Goal · What was built · Files · Commands run · Problems & fixes · Tests · Gate result · Next.**

### S0 — Scaffold ⬜
<!-- AGENT -->
### S1 — Node deterministic core ⬜
<!-- AGENT -->
### S2 — Python AI service ⬜
<!-- AGENT -->
### S3 — Integration ⬜
<!-- AGENT -->
### S4 — Web UI ⬜
<!-- AGENT -->
### S5 — Containers & Render config ⬜
<!-- AGENT -->
### S6 — Deploy ⬜
<!-- AGENT -->
### S7 — Polish & final acceptance ⬜
<!-- AGENT -->

## 6. How to run locally
<!-- AGENT: exact PowerShell commands: prerequisites, install, env files, start Ollama, start AI (uv), start API (pnpm), start web, run tests -->

## 7. API reference
<!-- AGENT: public endpoints with example request/response (from the real implementation); internal AI endpoints; env vars table -->

## 8. The recommendation engine explained
<!-- AGENT: explain in plain English with one worked example from a real persona: spend allocation → reward per card → fees → filters → score parts → ranking. Link to docs/04 -->

## 9. The RAG pipeline explained
<!-- AGENT: chunking → embedding → index → retrieval cutoffs → prompt → grounding check → streaming, with the real file names; include the lessons from the learn/ experiments -->

## 10. Deployment record
<!-- AGENT: Render services created, plans/sizes, env var NAMES (never values), URLs, order followed, issues hit and fixes, measured latencies (extract / faq / explanation), Plan A/B/C used -->

## 11. Known limitations & next steps
<!-- AGENT: honest list. Seed items: sample data only; in-memory sessions (single instance, lost on restart); CPU LLM latency; small-model quality; no auth/PII; rate limit per instance; path to Postgres/pgvector, admin portal, React Native, AWS (docs/09 §7) -->

## 12. Demo script
See `docs/09-DEMO-PROFILE.md` §6; <!-- AGENT: adjust to the real UI labels -->
