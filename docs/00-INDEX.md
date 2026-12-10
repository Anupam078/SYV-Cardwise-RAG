# CardWise — Project Documentation Index

| Doc | Read it for |
|---|---|
| `09-DEMO-PROFILE.md` | **Start here for the deploy-tonight build**: scope, cuts, stages S0–S7 with gates, Render plan, acceptance, demo script |
| `../IMPLEMENTATION.md` | Living record the agent maintains: architecture, flow, decision log, build journal, run/deploy notes |
| `../PROMPTS.md` | Copy-paste prompts for VS Code Copilot Agent mode |
| `01-PRD.md` | What we're building, user flow, requirements, success metrics |
| `02-TECH-STACK-DECISIONS.md` | **Why** each technology was chosen (incl. Node + Python split, FastAPI, hand-built RAG), alternatives, risks |
| `03-ARCHITECTURE.md` | Diagrams, repo layout, data model, public API, **internal AI API**, failure modes |
| `04-QUESTIONNAIRE-AND-ENGINE-SPEC.md` | The 10 questions, scoring formulas, filters (runs in Node) |
| `05-LLM-RAG-DESIGN.md` | Python AI service: providers, ingestion, retrieval, prompts, grounding checks |
| `06-DEPLOYMENT.md` | Env vars for both services, Render topology (5 resources), Dockerfiles, CI, AWS plan |
| `07-BUILD-PLAN.md` | Phases 0–10 in build-together order, with what you learn in each |
| `08-TESTING-AND-ACCEPTANCE.md` | Test layers (Vitest + pytest + contracts), scenarios, checklist |
| `DECISIONS-LOG.md` | Running log of deviations/decisions during the build |
| `reference/engine_prototype.py` | Numerical reference for the recommendation engine |

Data: `data/cards.seed.json` (12 fictional cards) · `data/questionnaire.json` · `data/glossary.md` · `data/personas.golden.json`.
Contracts: `contracts/ai/*.json` (examples for the Node ↔ Python API, tested on both sides).
Agent instructions: `.github/copilot-instructions.md` and `.github/instructions/*.instructions.md`.
Source of requirements: `Financial_Product_ai_dIscussion.docx` + project brief.
