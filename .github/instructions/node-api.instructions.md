---
applyTo: "apps/api/**,packages/shared/**"
---
# Node API rules
- TypeScript `strict`, no `any` (use `unknown` + Zod), ES modules, Fastify 5 with Zod validation on every route, config only via `config/env.ts` (fail fast).
- Modules: `catalog`, `questionnaire` (PURE), `recommendation` (PURE), `sessions`, `chat`, `ai-client`, `redirect`. Pure modules import nothing from fastify/fs/network/ai-client. Route handlers are thin.
- Interfaces first: `CardRepository` (JSON-backed), `SessionStore` (in-memory Map, TTL 2 h, cap 1000), `AiClient` (`HttpAiClient`, `FakeAiClient`, `DisabledAiClient` when `AI_ENABLED=false`).
- Error envelope everywhere: `{ error: { code, message, requestId } }`; never leak stack traces.
- `ai-client`: headers `X-Internal-Token`, `X-Request-Id`, `X-Contract-Version: 1`; timeouts extract 10 s / faq 22 s / explain 25 s; circuit breaker (3 failures → open 30 s); validate every response with Zod; AI failure must never become a user-visible 5xx — use the fallback.
- Engine must reproduce `data/personas.golden.json` (±1.0 score) — see `docs/04` and `docs/reference/engine_prototype.py`. Constants in one `constants.ts`.
- Redirect: only to `apply_url` hosts of active cards; log click as JSON to stdout.
- CORS allow-list from `CORS_ORIGINS`; helmet; simple in-memory rate limit.
- Tests in Vitest; use `FakeAiClient`, never a real Ollama.
