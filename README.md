# CardWise

CardWise is a demo credit-card recommender. Its questionnaire and estimates are
deterministic; later stages may add AI for extraction and explanations. All
products and rates in `data/cards.seed.json` are fictional sample data.

**Current stage:** S0/S1 are complete. The deterministic Node API works; the
web page and Python service are scaffolds, and AI/RAG is not integrated yet.

## Local setup

1. Install Node.js 24, pnpm 10, Python 3.13, and uv.
2. From PowerShell, run `corepack pnpm install`.
3. Run `uv sync --project services/ai --all-groups`.
4. Start the API with `corepack pnpm dev:api` and the AI service with
   `uv run --project services/ai python -m cardwise_ai`.
5. Start the web app with `corepack pnpm dev:web`.

The deterministic API works without the AI service. See `IMPLEMENTATION.md` for
the current stage, endpoints, and PowerShell verification commands.
