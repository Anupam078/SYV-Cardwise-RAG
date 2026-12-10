# 06 — Deployment (Render now, AWS later)

> **Demo profile notice (read first):** for the deploy-tonight build, `docs/09-DEMO-PROFILE.md` is authoritative and overrides this document where they conflict (notably: no Postgres/pgvector/Drizzle tonight; in-memory stores behind the same interfaces; Next.js static export; CI and extras cut). This document remains the production target.

## 1. Environments
| Env | Where | LLM |
|---|---|---|
| local | `docker compose` Postgres (`pgvector/pgvector`); Node API, Python AI service and Next.js run on the host | **Ollama installed natively** (`localhost:11434`) |
| render (MVP/demo) | 5 Render resources (below) | Ollama as a Render **private service** |
| aws (target) | ECS Fargate (api, ai, web) + RDS + ALB | Ollama on GPU EC2 (private) **or** Bedrock provider in the AI service |

## 2. Environment variables
### Node API (`apps/api`, validated in `config/env.ts`)
```
NODE_ENV=development|production
PORT=8080
DATABASE_URL=postgres://api_rw:...
CORS_ORIGINS=http://localhost:3000,https://<web-domain>
AI_BASE_URL=http://localhost:8000
INTERNAL_TOKEN=change-me          # same value as the AI service
AI_EXTRACT_TIMEOUT_MS=10000
AI_FAQ_TIMEOUT_MS=22000
AI_EXPLAIN_TIMEOUT_MS=25000
AI_BREAKER_FAILURES=3
AI_BREAKER_OPEN_MS=30000
RATE_LIMIT_PER_MIN=60
LOG_LEVEL=info
```
### Python AI service (`services/ai`) — see `05` §6
`DATABASE_URL` (role `ai_rw`), `INTERNAL_TOKEN`, `OLLAMA_BASE_URL`, `CHAT_MODEL`, `EMBED_MODEL`, `EMBED_DIM`, `LLM_*_TIMEOUT_S`, `LLM_MAX_CONCURRENCY`, `RAG_MIN_SIM`, `RAG_TOP_K`, `LOG_LEVEL`.
### Web (public)
`NEXT_PUBLIC_API_BASE_URL=https://<api-domain>`
`.env.example` files are committed; real secrets never are. Use a long random `INTERNAL_TOKEN` per environment.

## 3. Render topology
```mermaid
flowchart LR
  B[Browser] --> W[cardwise-web - Web service]
  B --> A[cardwise-api - Web service - Node]
  A --> P[(cardwise-db - Render Postgres + pgvector)]
  A -->|private :8000 + token| I[cardwise-ai - Private service - Python]
  I --> P
  I -->|private :11434| O[cardwise-ollama - Private service + disk]
```
| Resource | Type | Notes |
|---|---|---|
| `cardwise-db` | Render Postgres | `CREATE EXTENSION IF NOT EXISTS vector` in the first migration. Verify extension support in current Render docs. Create roles `api_rw`, `ai_rw` with one-time SQL (if role setup is painful for the MVP, use one role and log it in DECISIONS-LOG). |
| `cardwise-api` | Web service (Docker) | `healthCheckPath: /health`; pre-deploy: migrations; public. |
| `cardwise-ai` | **Private service** (Docker) | Small plan is likely enough (no model in memory — Ollama holds it); `healthCheckPath: /health`; not reachable from the internet. |
| `cardwise-ollama` | **Private service** (Docker) + **persistent disk** `/root/.ollama` (~10 GB) | Paid plan only (no disks on free). Start at **8 GB RAM** for a 3B model; 4 GB only with a ~1–1.5B model. Re-verify in the deploy phase. |
| `cardwise-web` | Web service | needs `NEXT_PUBLIC_API_BASE_URL`. |
Free-tier note: free web services spin down after ~15 min idle — fine for demo web/API, **not** for AI or Ollama. Keep all resources in the same region so private networking works.

### `infra/render/ollama/Dockerfile`
```dockerfile
FROM ollama/ollama:latest        # PIN a specific version tag before production
ENV OLLAMA_HOST=0.0.0.0:11434 OLLAMA_KEEP_ALIVE=-1 OLLAMA_NUM_PARALLEL=1
COPY start.sh /start.sh
RUN chmod +x /start.sh
ENTRYPOINT ["/start.sh"]
```
### `infra/render/ollama/start.sh`
```sh
#!/bin/sh
set -e
ollama serve &
PID=$!
until ollama list >/dev/null 2>&1; do sleep 1; done
for m in "${CHAT_MODEL:-qwen2.5:3b-instruct}" "${EMBED_MODEL:-nomic-embed-text}"; do
  ollama pull "$m"              # no-op when already on the disk
done
wait $PID
```
### `services/ai/Dockerfile` (build context = repo root)
```dockerfile
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:<pinned-version> /uv /bin/uv
WORKDIR /app
COPY services/ai/pyproject.toml services/ai/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY services/ai/src ./src
RUN uv sync --frozen --no-dev

FROM python:3.12-slim
RUN useradd -m app
WORKDIR /app
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn","cardwise_ai.main:app","--host","0.0.0.0","--port","8000"]
```
(Include `data/glossary.md` in the image or mount it; the agent/we decide in the deploy phase.)
### `infra/render/render.yaml` (skeleton — validate against https://render.com/docs/blueprint-spec before use)
```yaml
databases:
  - name: cardwise-db
    plan: <choose current Postgres plan>
services:
  - type: web
    name: cardwise-api
    runtime: docker
    dockerfilePath: apps/api/Dockerfile
    dockerContext: .
    healthCheckPath: /health
    preDeployCommand: pnpm --filter api db:migrate
    envVars:
      - { key: DATABASE_URL, fromDatabase: { name: cardwise-db, property: connectionString } }
      - { key: AI_BASE_URL, value: "http://cardwise-ai:8000" }   # confirm private hostname/port format
      - { key: INTERNAL_TOKEN, generateValue: true }
      - { key: CORS_ORIGINS, sync: false }
  - type: pserv
    name: cardwise-ai
    runtime: docker
    dockerfilePath: services/ai/Dockerfile
    dockerContext: .
    plan: <small plan>
    envVars:
      - { key: DATABASE_URL, sync: false }          # ai_rw connection string
      - { key: INTERNAL_TOKEN, sync: false }        # must equal the API's value
      - { key: OLLAMA_BASE_URL, value: "http://cardwise-ollama:11434" }
      - { key: CHAT_MODEL, value: "qwen2.5:3b-instruct" }
      - { key: EMBED_MODEL, value: "nomic-embed-text" }
  - type: pserv
    name: cardwise-ollama
    runtime: docker
    dockerfilePath: infra/render/ollama/Dockerfile
    plan: <plan with >= 8 GB RAM>
    disk: { name: ollama-models, mountPath: /root/.ollama, sizeGB: 10 }
  - type: web
    name: cardwise-web
    runtime: docker
    dockerfilePath: apps/web/Dockerfile
    envVars:
      - { key: NEXT_PUBLIC_API_BASE_URL, sync: false }
```
Because `INTERNAL_TOKEN` must be identical in two services, set it once in an Environment Group (or set manually in both). After first deploy, run once: `pnpm --filter api seed` then `uv run python -m cardwise_ai.ingest` (Render shell/one-off job). Both are idempotent.

## 4. Node API Dockerfile requirements
Multi-stage (deps → build → runtime), `node:<lts>-slim`, non-root user, production deps only, `HEALTHCHECK`, handles SIGTERM (graceful ≤ 10 s).

## 5. CI (`.github/workflows/ci.yml`)
Two parallel jobs + one gate:
- **node:** pnpm install (cached) → lint → typecheck → unit + golden tests → integration tests (pgvector service container, `FakeAiClient`) → build api + web.
- **python:** `uv sync --frozen` → `ruff check` + `ruff format --check` → `mypy --strict` → `pytest` (FakeProvider; integration tests against the pgvector container with deterministic fake embeddings).
- **contracts:** both suites parse `contracts/ai/*.json`; fail on mismatch.
On main: build images; Render auto-deploy.

## 6. Smoke test (`scripts/smoke.sh`)
1. API `/health` 200; `/ready` → `db ok`, `ai` ok|degraded. 2. `POST /v1/sessions` → question 1. 3. Post answers for a fixed persona → `complete`. 4. `GET /recommendations` → expected top-1. 5. `GET .../explanation` → ends with `done` or `fallback` within 30 s. 6. FAQ text ("what is a fee waiver?") → `faq_answer` or a graceful fallback turn. 7. `GET /redirect/:id` → 302.

## 7. AWS migration plan (post-MVP)
| Render | AWS |
|---|---|
| cardwise-api | ECS Fargate (≥2 tasks) behind an ALB; idle timeout ≥ 60 s for SSE; ECR |
| cardwise-ai | ECS Fargate service in private subnets; reached via Service Connect / internal ALB; same `INTERNAL_TOKEN` from Secrets Manager |
| cardwise-web | Fargate or Amplify Hosting |
| Render Postgres | RDS PostgreSQL / Aurora with `pgvector`; Multi-AZ; backups; `pg_dump`/restore |
| Ollama private service | EC2 GPU instance (private subnet) **or** a `BedrockProvider` class in the AI service (`LLM_PROVIDER` env) |
| env vars | Secrets Manager / SSM |
| logs | CloudWatch (JSON logs from both services) |
| rate limit | move to a shared store before >1 API task |
| IaC | AWS CDK (TypeScript) in `infra/aws` |
Cut-over: provision → restore DB → deploy images → smoke → switch DNS → keep Render a week for rollback.

## 8. Pre-demo checklist
- [ ] Sample-data banner visible - [ ] CORS locked to the web origin - [ ] AI service not publicly reachable - [ ] `INTERNAL_TOKEN` set and equal in both services - [ ] Rate limiting on - [ ] No secrets in repo/logs - [ ] `/ready` shows AI/LLM status - [ ] Models pulled and warmed - [ ] Seed + ingest done - [ ] Smoke test green - [ ] Disclaimer reviewed by someone responsible for compliance.
