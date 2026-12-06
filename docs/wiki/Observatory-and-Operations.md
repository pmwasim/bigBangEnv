# Observatory and Operations

## Living World Observatory (`observatory.py`, `web/`)
```bash
bigbang observatory --demo --host 127.0.0.1 --port 8888
```
- **API**: `GET /api/universe` (includes `world.trace_spans`, `world.swarm`, `world.ops_queue`, `world.memory_stats`) and `POST /api/pulse` (`research`, `plan`, `code`, `worktree_code`, `ops_diagnose`, `ops_propose`, `ops_approve`, `ops_reject`, `memory_search`, `traces`, `swarm`).
- **3D UI**: Three.js scene (`web/index.html`, `web/app.js`) with spark pulse selector and live place/span/swarm inspector.

## Private Remote Access (Zero Public Subdomains)
- `deploy/setup-warp-tunnel.sh` configures Cloudflare WARP private CIDR routing (`192.168.1.111/32`) and optional `code-server` on `:8443` without exposing public DNS records on `qloudihub.com`.
