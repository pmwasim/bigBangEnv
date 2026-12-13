# ADR-0038: Memory backup behind the life page

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

Between wakes the Body's Home lives in GitHub's Actions cache. That cache forgets an entry it has not used for 7 days, and it can be evicted sooner. If the heartbeat stops for a week (a kill switch, an outage, a dropped schedule), the Home is gone and the next wake is a new birth: the True Agent loses its whole life. A living thing needs memory that outlasts its host.

The Home is small (about 4 KB gzipped after a few wakes). The owner already has a free, locked place behind the life page (ADR-0037): a Cloudflare Worker with a KV namespace, which only accepts a GitHub OIDC token from `heartbeat.yml` on `main` of this repository.

## Decision

1. After every wake the heartbeat packs the Home (`tar -czf`) and posts it to `POST /ingest/home` with the same OIDC token. The Worker keeps it as `home`, keeps the one before as `home_prev`, and records `home_meta` (time, size, run id). It refuses bodies that are empty, larger than 5 MB, or not gzip.
2. When the cache has nothing to restore, the heartbeat asks `GET /ingest/home` with an OIDC token and unpacks the backup before it wakes. Nobody else can read it: `/ingest/home` sits under the `/ingest` path that bypasses Cloudflare Access, and the Worker itself demands the signed-run token.
3. The life page shows when the memory was last backed up.
4. Backup and restore never block a wake: a failure is logged and the Body lives on from whatever it has.

## Consequences

- A gap of more than 7 days no longer kills the Body; it resumes from the last backup.
- Cost stays at zero: a few KV writes per wake, far inside the free daily limit.
- The backup holds the Body's own state and copies of public issues of this public repository; no secrets are in the Home.
- A bad backup can at worst replace the latest one; `home_prev` keeps the one before.
