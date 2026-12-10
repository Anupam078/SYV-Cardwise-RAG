# Prompts for VS Code GitHub Copilot (Agent mode)

**Before you paste anything:** follow the setup in the chat (extract this pack over your `cardwise` folder, open that folder in VS Code, switch Copilot Chat to **Agent** mode, choose the strongest model available). After the first reply, check the *References* list shows `.github/copilot-instructions.md` — that proves the instructions are loaded.
Paste prompts one at a time. Review the gate result each time. If Copilot stops midway, use the CONTINUE prompt.

---
## PROMPT 1 — Kickoff + S0 + S1
```
You are the lead engineer for "CardWise", which must be deployed as a working demo THIS EVENING. Read, in order: .github/copilot-instructions.md (already loaded), docs/09-DEMO-PROFILE.md (authoritative scope and stages), IMPLEMENTATION.md, docs/02-TECH-STACK-DECISIONS.md, docs/03-ARCHITECTURE.md (§5 API contracts), docs/04-QUESTIONNAIRE-AND-ENGINE-SPEC.md, and skim docs/05, data/, contracts/ai/, docs/reference/engine_prototype.py and services/ai/learn/. Where docs 01-08 conflict with docs/09, docs/09 wins.

Then do Stage S0 and Stage S1 from docs/09 section 4, fully, including their gates (run the commands yourself, fix failures). Work in small verified steps. Do not ask me questions unless you are truly blocked; choose the simplest option and record it in IMPLEMENTATION.md.

Mandatory: maintain IMPLEMENTATION.md as you go. When S0 and S1 are done, fill the S0/S1 journal entries (what you built, files, commands, problems and fixes, test results, gate result), add every decision you made to the Decision Log (D-015 onward) with reasons and alternatives, update sections 3, 6, 7 and 8 with what now really exists, and set the stage status icons.

I am on Windows PowerShell: everything you write and every command you tell me to run must work there. Do not start S2. When finished, reply with: what works, the exact PowerShell commands for me to verify S0/S1 myself, anything that deviates from the docs, and the one thing most likely to go wrong next.
```

## PROMPT 2 — S2 (Python AI service)
```
Continue CardWise. Read IMPLEMENTATION.md and docs/09 section 4 (S2), docs/05, contracts/ai/*.json and services/ai/learn/03_in_memory_rag.py. Implement Stage S2 fully, including its gate: the AI service with LLMProvider/OllamaProvider/FakeProvider, in-memory vector index with keyword fallback and background rebuild, retriever with the cutoffs in docs/09 section 3, grounding checks (number-set AND entity-scoped; add a unit test reproducing the lounge-visits 2<->16 swap and make it fail the check), prompts, and endpoints /health, /ready, /v1/extract, /v1/faq, /v1/explain/stream, /v1/search with token auth. Tests use FakeProvider; add a pytest "live" marker suite (skipped by default) porting the cases from services/ai/learn/03b_rag_eval.py if that file exists. Make sure the service starts quickly even if Ollama is down. Update IMPLEMENTATION.md (journal S2, new decisions, sections 6, 7, 9). Do not start S3. Reply with verification commands for PowerShell and anything I must run in Ollama (for example ollama pull qwen2.5:3b-instruct).
```

## PROMPT 3 — S3 (Integration)
```
Continue CardWise. Read IMPLEMENTATION.md, docs/09 (S3), docs/03 sections 5-6, docs/08 section 2. Implement Stage S3 fully with its gate: the Node ai-client (Http, Fake, Disabled for AI_ENABLED=false) with breaker/timeouts/headers and Zod validation; Zod mirrors of the internal contract; contract tests on contracts/ai/*.json on BOTH sides (Vitest and pytest); the chat orchestrator (deterministic parse, then AI extract, then clarify/faq/off_topic/back/restart; the FAQ routing rule that sends which/best/compare questions to a canned reply); SSE explanation relay with template fallback built from the engine's reasons; PII redaction; /ready showing ai and llm status. Add tests for scenarios 1-9 of docs/08 using FakeAiClient. Then give me PowerShell commands to run the whole stack locally with the real AI service and Ollama, and to test with the AI service stopped. Update IMPLEMENTATION.md. Do not start S4.
```

## PROMPT 4 — S4 (Web UI)
```
Continue CardWise. Read IMPLEMENTATION.md, docs/09 (S4), docs/01 sections 4-5, .github/instructions/web.instructions.md and docs/03 section 5.1. Implement Stage S4 with its gate: the Next.js static-export chat UI in apps/web talking only to the Node API (NEXT_PUBLIC_API_BASE_URL), all states listed in the web instructions (chips, multi-select with confirm, progress, typing indicator, Back, Start over, FAQ answers with sources, result cards with estimate wording, closest matches, streamed explanation with silent fallback, sample-data banner, disclaimer, error/retry, 404 session recovery, mobile layout). Make it look polished and trustworthy (clean typography, clear hierarchy, accessible contrast). Update IMPLEMENTATION.md. Give me the PowerShell commands to run it against the local API.
```

## PROMPT 5 — S5 + S7 prep (containers, Render config, docs)
```
Continue CardWise. Read IMPLEMENTATION.md and docs/09 (S5, S6, S7) and docs/06. Check Render's CURRENT documentation for Blueprint syntax, private service networking, static sites and plan names before writing config; tell me anything in the docs that is outdated. Implement Stage S5: Dockerfiles (api, ai, ollama) with build context at repo root and data/ included, docker-compose.demo.yml, render.yaml, scripts/smoke.ps1 and smoke.sh, and docs/DEPLOY_RENDER.md with click-by-click dashboard steps (as an alternative to the Blueprint), env var tables (names only), the deploy ORDER from docs/09 S6 (api + static web first with AI_ENABLED=false, then ollama + ai), and plans A/B/C. If Docker is available, build and test; if not, do a careful self-review and record it. Also write the README and finish every section of IMPLEMENTATION.md. Do not deploy anything yourself; give me exact steps.
```

## PROMPT 6 — Deploy help (paste when you are deploying)
```
We are on Stage S6 of CardWise. Here is where I am: <what you did / which service>. Here is the error or log output: <paste>. Diagnose using docs/09 and docs/DEPLOY_RENDER.md, give me the smallest fix, and tell me exactly which setting or file to change. Then update IMPLEMENTATION.md section 10 with the problem and the fix.
```

## CONTINUE (if Copilot stops midway)
```
Continue where you stopped. First open IMPLEMENTATION.md and the git status to see what is done, then finish the current stage and its gate, update IMPLEMENTATION.md, and report. Do not start the next stage.
```

## FIX (when a gate fails and it loops)
```
Stop changing things. Re-read the failing test or command output carefully, state the root cause in two sentences, then make the smallest change that fixes it and re-run the gate. Record the problem and fix in IMPLEMENTATION.md.
```
