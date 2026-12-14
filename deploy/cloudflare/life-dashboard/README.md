# bigBangEnv life dashboard (Cloudflare Worker)

A small page that shows whether the True Agent is alive, how old it is, what it handled and whether it wakes leaner. The heartbeat sends it the Body's `life status` after every wake. See ADR-0037.

## How the heartbeat proves who it is

No shared secret. The heartbeat asks GitHub for an OIDC token (audience `bigbang-life`) and the Worker checks it against GitHub's public keys. It accepts only a run of `.github/workflows/heartbeat.yml` on `main` in `pmwasim/bigBangEnv`. Anything else gets 403 and nothing is stored.

## Set it up (free plan)

1. Create a KV namespace called `BIGBANG_LIFE` and a Worker called `bigbang-life` from `worker.js`, with the KV namespace bound as `LIFE` and a plain-text variable `REPOSITORY = pmwasim/bigBangEnv` (or run `wrangler deploy` here after putting the namespace id in `wrangler.toml`).
2. Turn on the Worker's `workers.dev` address.
3. The heartbeat posts to the owner's dashboard (https://bigbang-life.pmwasim-account.workers.dev) by default. To point it elsewhere, add an Actions **variable** (not a secret) named `BIGBANG_DASHBOARD_URL` with the Worker's address. The next heartbeat fills the page.
4. To make the page private, put Cloudflare Access (Zero Trust, free plan) in front of the address and allow only your own email. Leave `/ingest` reachable for the heartbeat by adding an Access bypass for that one path.

5. Optional, the pacemaker (ADR-0040): GitHub's own schedule does not always fire. Every 30 minutes the Worker checks whether a wake has arrived in the last 6 h 15 min, and if not, starts one. For that it needs a Worker **secret** `GITHUB_DISPATCH_TOKEN`: a fine-grained GitHub token for `pmwasim/bigBangEnv` only, with the single permission *Actions: Read and write*. Without it the pacemaker stays off and the page says so.

It also keeps the memory backup (ADR-0038) at `/ingest/home`, under the same bypass and the same signed-run check.

The page shows only vitals (mode, age, counts, per-day cost). It never shows issue text, keys or account ids.

## Tests

`node worker.test.mjs` (also run by `tests/test_life_dashboard.py`).
