# ADR-0037: Life dashboard on Cloudflare, fed by the heartbeat over GitHub OIDC

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

The owner prefers a dashboard he can check over alerts. Each heartbeat run already writes `life status` to its run page, but that page is one run deep and lives among CI noise. The combined plan gives Cloudflare's free plan the "private dashboard" role. Feeding it must not create a new secret to manage: every extra key is one more thing the owner has to create, store and rotate.

## Decision

1. A Cloudflare Worker (`deploy/cloudflare/life-dashboard/worker.js`) with one KV namespace keeps the latest life status and a short history, and serves a plain dark page and `/api/latest`.
2. The heartbeat posts to `/ingest` with a GitHub Actions OIDC token (`id-token: write`, audience `bigbang-life`). The Worker verifies the RS256 signature against GitHub's published keys and accepts only `heartbeat.yml` on `main` in the configured repository. No shared secret exists.
3. The step runs only when the repository variable `BIGBANG_DASHBOARD_URL` is set, so the heartbeat works the same without a dashboard.
4. Privacy comes from Cloudflare Access in front of the page; the payload carries vitals only (no issue text, keys or account ids), and the page escapes everything it shows under a strict content security policy.

## Consequences

- The dashboard costs nothing on the free plan and adds no secret.
- Deploying it creates resources in the owner's Cloudflare account, so that step waits for the owner's yes.
- Until Access is turned on, anyone with the address can read the vitals; they are already public on the repository's run pages.

## Amendment (2026-12-13)

The dashboard is now live in the owner's Cloudflare account and locked with Cloudflare Access (only the owner may view it; `/ingest` bypasses Access because the Worker checks the GitHub OIDC token itself). Because the agent's GitHub access cannot set repository variables, the heartbeat now uses the owner's dashboard address by default and the variable `BIGBANG_DASHBOARD_URL` only overrides it. The step runs only in `pmwasim/bigBangEnv`, so forks do not post.
