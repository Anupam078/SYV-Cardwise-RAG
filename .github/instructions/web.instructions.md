---
applyTo: "apps/web/**"
---
# Web (Next.js) rules
- App Router, TypeScript strict, Tailwind. **Static export** (`output: 'export'`, no server features, no API routes) so it deploys as a Render Static Site. API base URL from `NEXT_PUBLIC_API_BASE_URL` (build-time).
- UI only: no scoring/filtering/ranking logic. Types come from `packages/shared`. Call only the Node API.
- Chat UX: quick-reply chips + free-text box; multi-select with Confirm; "Question n of N" progress; typing indicator; Back; Start over; on 404 session → silently start a new session.
- Result cards: name, issuer, network, fees (joining/annual/effective), estimated net ₹/year labelled "estimate", reasons, caveats, cashback highlights, confidence, Apply button (opens `applyUrl` in a new tab), AI explanation via `EventSource` on the explanation endpoint (show template text on `fallback` without error styling). "Closest matches" variant. Sample-data banner and disclaimer always visible on results.
- Render LLM text as plain text (no HTML injection). Responsive, mobile-first; ARIA live region for new messages; keyboard operable; friendly error/retry states.
- Keep the API client in one file (`lib/api.ts`).
