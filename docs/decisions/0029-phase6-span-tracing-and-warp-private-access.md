# ADR-0029: Phase 6 — Execution Span Tracing & Zero-Subdomain WARP Private Access

## Context
1. Organisms and Observatory endpoints (`research`, `plan`, `code`, `worktree_code`, `ops_*`) needed per-step latency & error visibility without heavy external telemetry collectors.
2. Exposing internal SSH, Observatory (`:8888`), or remote IDE services on public subdomains of `qloudihub.com` unnecessarily publishes internal infrastructure names in Certificate Transparency logs and widens cookie/session scope.

## Decision
1. **Zero-Dependency Span Tracer (`src/bigbang/tracing.py`)**:
   - Implemented `SpanRecorder` (bounded thread-safe ring buffer) recording `span_id`, `trace_id`, `parent_id`, `name`, `kind`, `duration_ms`, `status`, and `attrs`.
   - Exposed `world.trace_spans` in `GET /api/universe`, `POST /api/pulse` (`kind="traces"`), and **Trace Spans** in the Observatory Web UI.
2. **Zero-Subdomain Cloudflare WARP Private Network (`deploy/setup-warp-tunnel.sh`)**:
   - Added an idempotent VM 300 setup script configuring `cloudflared` private CIDR routing (`192.168.1.111/32` via Cloudflare Zero Trust WARP) and optional `code-server` on `:8443` with **zero public DNS records** on `qloudihub.com`.
3. **Repo & Packaging Hygiene**:
   - Ignored `.DS_Store` and SQLite `*.db*` files in `.gitignore` and added a non-editable `pip install --no-deps .` package-data check in `.github/workflows/ci.yml`.
