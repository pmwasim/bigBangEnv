// bigBangEnv life dashboard: a small Cloudflare Worker (ADR-0037).
//
// POST /ingest  The heartbeat workflow sends the Body's life status after each wake.
//               It proves who it is with a GitHub Actions OIDC token, so no shared
//               secret exists anywhere: only a run of heartbeat.yml on main in the
//               configured repository is accepted.
// GET  /        A plain, dark page: is it alive, how old, what it did, is it leaner.
// GET  /api/latest  The same data as JSON.
// POST /ingest/home  The heartbeat backs up its home (a gzipped tar of its memory)
//                    after each wake, with the same signed-run check (ADR-0038).
// GET  /ingest/home  The heartbeat fetches that backup when GitHub's cache has
//                    forgotten the home. Same check; nobody else can read it.
//
// Pacemaker (ADR-0040): a Cron Trigger checks every 30 minutes. If no wake has reached
//                    this page for over 6 h 15 min, it starts the heartbeat itself
//                    (workflow_dispatch). It needs the secret GITHUB_DISPATCH_TOKEN, a
//                    fine-grained GitHub token for this one repository with Actions
//                    write only; without it the pacemaker stays off and says so.
//
// Storage: one KV namespace bound as LIFE ("latest", a short history, and the
// home backup "home" with the one before it kept as "home_prev").
// Privacy: Cloudflare Access locks the page; /ingest (and /ingest/home under it)
// bypasses Access because the Worker checks the GitHub OIDC token itself.

const ISSUER = "https://token.actions.githubusercontent.com";
const AUDIENCE = "bigbang-life";
const MAX_BODY = 64 * 1024;
const HISTORY = 120;
const MAX_HOME = 5 * 1024 * 1024;
const HEART_GAP_MS = (6 * 60 + 15) * 60 * 1000; // one heartbeat interval plus 15 minutes of grace
const PACE_RETRY_MS = 60 * 60 * 1000; // after pacing, give the started wake an hour to land

export async function pacemaker(env, opts) {
  const now = opts.now() * 1000;
  const note = async (outcome) => {
    await env.LIFE.put("pacer", JSON.stringify({ at: new Date(now).toISOString().slice(0, 19), outcome }));
    return outcome;
  };
  if (!env.GITHUB_DISPATCH_TOKEN) return "off: no dispatch token";
  const latest = JSON.parse((await env.LIFE.get("latest")) || "null");
  const last = latest && latest.received_at ? Date.parse(`${latest.received_at}Z`) : 0;
  if (last && now - last < HEART_GAP_MS) return "heart is beating";
  const pacer = JSON.parse((await env.LIFE.get("pacer")) || "null");
  if (pacer && pacer.outcome === "paced" && now - Date.parse(`${pacer.at}Z`) < PACE_RETRY_MS) return "waiting for the paced wake";
  const res = await opts.fetch(
    `https://api.github.com/repos/${env.REPOSITORY}/actions/workflows/heartbeat.yml/dispatches`,
    { method: "POST", body: JSON.stringify({ ref: "main" }), headers: {
      authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`, accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28", "user-agent": "bigbang-life-pacemaker", "content-type": "application/json" } },
  );
  return note(res.status === 204 ? "paced" : `dispatch refused (HTTP ${res.status})`);
}

function b64urlToBytes(s) {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

function b64urlJson(s) {
  return JSON.parse(new TextDecoder().decode(b64urlToBytes(s)));
}

export async function verifyGithubOidc(token, env, nowSeconds, fetchJwks) {
  const parts = String(token || "").split(".");
  if (parts.length !== 3) throw new Error("malformed token");
  const header = b64urlJson(parts[0]);
  const claims = b64urlJson(parts[1]);
  if (header.alg !== "RS256") throw new Error("unexpected algorithm");
  const jwks = await fetchJwks();
  const jwk = (jwks.keys || []).find((k) => k.kid === header.kid);
  if (!jwk) throw new Error("unknown signing key");
  const key = await crypto.subtle.importKey(
    "jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"],
  );
  const ok = await crypto.subtle.verify(
    "RSASSA-PKCS1-v1_5", key, b64urlToBytes(parts[2]),
    new TextEncoder().encode(`${parts[0]}.${parts[1]}`),
  );
  if (!ok) throw new Error("bad signature");
  const repo = String(env.REPOSITORY || "").toLowerCase();
  const checks = [
    [claims.iss === ISSUER, "issuer"],
    [claims.aud === AUDIENCE, "audience"],
    [typeof claims.exp === "number" && claims.exp > nowSeconds, "expired"],
    [String(claims.repository || "").toLowerCase() === repo && repo !== "", "repository"],
    [claims.ref === "refs/heads/main", "branch"],
    // Exact match: the heartbeat workflow file on main, nothing else (only the owner/repo part is case-folded).
    [String(claims.workflow_ref || "").toLowerCase() === `${repo}/.github/workflows/heartbeat.yml@refs/heads/main`, "workflow"],
  ];
  for (const [pass, name] of checks) if (!pass) throw new Error(`claim rejected: ${name}`);
  return claims;
}

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function page(latest, backup, pacer, armed) {
  if (!latest) {
    return `<!doctype html><meta charset="utf-8"><title>bigBangEnv life</title>
<style>body{background:#0f1115;color:#e6e6e6;font:16px system-ui;margin:3rem}</style>
<h1>bigBangEnv life</h1><p>No wake reported yet. The next heartbeat will fill this page.</p>`;
  }
  const s = latest.status || {};
  const v = (latest.wake && latest.wake.vitals) || {};
  const days = Array.isArray(s.days) ? s.days.slice(-14) : [];
  const leaner = s.leaner === true ? "Yes" : s.leaner === false ? "Not yet" : "Too early to tell";
  const rows = days.map((d) => `<tr><td>${esc(d.day)}</td><td>${esc(d.wakes)}</td><td>${esc(d.issues_sorted ?? d.issues)}</td>
<td>${esc(d.brain_calls_per_issue ?? "-")}</td><td>${esc(d.energy_per_issue ?? "-")}</td></tr>`).join("");
  const card = (label, value) => `<div class="card"><div class="l">${esc(label)}</div><div class="v">${esc(value)}</div></div>`;
  return `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>bigBangEnv life</title>
<style>
body{background:#0f1115;color:#e6e6e6;font:16px system-ui;margin:2rem;max-width:960px}
h1{font-weight:600}.muted{color:#8a8f98}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.card{background:#181b22;border-radius:12px;padding:14px}.l{color:#8a8f98;font-size:13px}.v{font-size:22px;margin-top:4px}
table{width:100%;border-collapse:collapse;margin-top:12px}td,th{padding:8px;border-bottom:1px solid #262a33;text-align:left}
a{color:#7aa7ff}
</style>
<h1>bigBangEnv life</h1>
<p class="muted">Last wake ${esc(latest.received_at)} UTC on ${esc(latest.run && latest.run.host || "GitHub")}.
${latest.run && latest.run.url ? `<a href="${esc(latest.run.url)}">Run page</a>` : ""}</p>
<div class="grid">
${card("Mode", v.operating_mode || s.operating_mode || "-")}
${card("Stage", s.stage || v.stage || "-")}
${card("Generation", s.generation ?? v.generation ?? "-")}
${card("Wakes lived", s.wakes_lived ?? "-")}
${card("Age (ticks)", s.age_ticks ?? v.age_ticks ?? "-")}
${card("Issues read", s.issues_read ?? "-")}
${card("Issues sorted in its own notes", s.issues_sorted ?? "-")}
${card("Wakes leaner?", leaner)}
${card("Memory backup", backup ? `${backup.at} UTC` : "none yet")}
${card("Pacemaker", !armed ? "off: needs its GitHub key" : pacer ? `${pacer.outcome}, ${pacer.at} UTC` : "on, has not had to act")}
</div>
<p class="muted">It only reads GitHub. Sorting happens in its own notes; nothing on GitHub is changed.</p>
<h2>Day by day</h2>
<table><tr><th>Day (UTC)</th><th>Wakes</th><th>Issues sorted</th><th>Brain calls / issue</th><th>Energy / issue</th></tr>${rows}</table>
<p class="muted">Soul ${esc(s.soul_id || v.soul_id || "-")}. Born ${esc(s.born_at || "-")}.</p>`;
}

async function githubJwks() {
  const res = await fetch(`${ISSUER}/.well-known/jwks`, { cf: { cacheTtl: 3600 } });
  if (!res.ok) throw new Error("jwks unavailable");
  return res.json();
}

async function signedRun(request, env, opts) {
  const auth = request.headers.get("Authorization") || "";
  try {
    return await verifyGithubOidc(auth.replace(/^Bearer\s+/i, ""), env, opts.now(), opts.jwks);
  } catch {
    return null;
  }
}

export async function handle(request, env, opts) {
    const url = new URL(request.url);
    if (url.pathname === "/ingest/home" && (request.method === "POST" || request.method === "GET")) {
      const claims = await signedRun(request, env, opts);
      if (!claims) return new Response("forbidden", { status: 403 });
      if (request.method === "GET") {
        const bytes = await env.LIFE.get("home", "arrayBuffer");
        if (!bytes) return new Response("no backup yet", { status: 404 });
        return new Response(bytes, { headers: { "content-type": "application/gzip", "cache-control": "no-store" } });
      }
      const bytes = await request.arrayBuffer();
      if (bytes.byteLength === 0) return new Response("empty", { status: 400 });
      if (bytes.byteLength > MAX_HOME) return new Response("too large", { status: 413 });
      const gz = new Uint8Array(bytes.slice(0, 2));
      if (gz[0] !== 0x1f || gz[1] !== 0x8b) return new Response("not gzip", { status: 400 });
      const previous = await env.LIFE.get("home", "arrayBuffer");
      if (previous) await env.LIFE.put("home_prev", previous);
      await env.LIFE.put("home", bytes);
      const meta = { at: new Date(opts.now() * 1000).toISOString().slice(0, 19), bytes: bytes.byteLength,
        run_id: claims.run_id ?? null };
      await env.LIFE.put("home_meta", JSON.stringify(meta));
      return new Response("ok");
    }
    if (request.method === "POST" && url.pathname === "/ingest") {
      if (!(await signedRun(request, env, opts))) return new Response("forbidden", { status: 403 });
      const text = await request.text();
      if (text.length > MAX_BODY) return new Response("too large", { status: 413 });
      let body;
      try { body = JSON.parse(text); } catch { return new Response("bad json", { status: 400 }); }
      const entry = { ...body, received_at: new Date().toISOString().slice(0, 19) };
      const history = JSON.parse((await env.LIFE.get("history")) || "[]");
      history.push({ at: entry.received_at, status: { leaner: body.status && body.status.leaner,
        issues_sorted: body.status && body.status.issues_sorted } });
      await env.LIFE.put("latest", JSON.stringify(entry));
      await env.LIFE.put("history", JSON.stringify(history.slice(-HISTORY)));
      return new Response("ok");
    }
    if (request.method === "GET" && url.pathname === "/api/latest") {
      return new Response((await env.LIFE.get("latest")) || "null", {
        headers: { "content-type": "application/json", "cache-control": "no-store" },
      });
    }
    if (request.method === "GET" && url.pathname === "/") {
      const latest = JSON.parse((await env.LIFE.get("latest")) || "null");
      const backup = JSON.parse((await env.LIFE.get("home_meta")) || "null");
      const pacer = JSON.parse((await env.LIFE.get("pacer")) || "null");
      return new Response(page(latest, backup, pacer, Boolean(env.GITHUB_DISPATCH_TOKEN)), {
        headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store",
          "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'" },
      });
    }
    return new Response("not found", { status: 404 });
}

export default {
  fetch(request, env) {
    return handle(request, env, { now: () => Math.floor(Date.now() / 1000), jwks: githubJwks });
  },
  scheduled(event, env, ctx) {
    ctx.waitUntil(pacemaker(env, { now: () => Math.floor(Date.now() / 1000), fetch }));
  },
};
