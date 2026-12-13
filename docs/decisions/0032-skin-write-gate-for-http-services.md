# ADR-0032: Skin write gate for the HTTP services

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

The Observatory (`:8888`) and the SharedWorld daemon (`:8787`) accepted every `POST` from anyone who could reach them, and the systemd units bound them to `0.0.0.0`. `POST /api/pulse` can approve owner operations (`ops_approve`, `worktree_commit`), so anyone on the network could act with Owner authority. That breaks principle P2 (explicit authority ladder) and is a blocker before the True Agent gets real hands in its new home (Claude cloud, GitHub runs and Cloudflare), where its window may be reachable from outside.

## Decision

1. A small stdlib module, `gate.py`, is the Skin's door for HTTP services. Reading stays open; every write needs the write token.
2. The token comes from `--write-token` or `BIGBANG_WRITE_TOKEN`, is compared in constant time and is never logged. Clients send `Authorization: Bearer <token>` (or `X-Bigbang-Token`). `WorldClient` and the Observatory page attach it automatically; the page asks once on a 401 and keeps it in the browser.
3. **Fail closed:** a service bound beyond loopback with no token refuses to start. `--insecure-open-door` exists only for a deliberately trusted lab network.
4. The systemd units read the token from `/etc/bigbang/gate.env`.

## Consequences

- Writes on a public bind now need a token; old deployments must add `/etc/bigbang/gate.env` before restart.
- Loopback development and every existing test are unchanged.
- The gate is one shared token per service, not per-user identity. Per-Body identities stay with the `Skin` HMAC attestation (ADR-0016).
