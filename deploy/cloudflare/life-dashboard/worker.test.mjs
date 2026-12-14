// Run with: node deploy/cloudflare/life-dashboard/worker.test.mjs (tests/test_life_dashboard.py runs it).
import assert from "node:assert/strict";
import worker, { handle, pacemaker, verifyGithubOidc } from "./worker.js";

const enc = (obj) => Buffer.from(JSON.stringify(obj)).toString("base64url");
const { publicKey, privateKey } = await crypto.subtle.generateKey(
  { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" },
  true, ["sign", "verify"],
);
const jwk = { ...(await crypto.subtle.exportKey("jwk", publicKey)), kid: "k1" };
const jwks = async () => ({ keys: [jwk] });
const now = 1_800_000_000;
const env = { REPOSITORY: "pmwasim/bigBangEnv" };

async function token(overrides = {}, header = {}) {
  const claims = {
    iss: "https://token.actions.githubusercontent.com", aud: "bigbang-life", exp: now + 300,
    repository: "pmwasim/bigBangEnv", ref: "refs/heads/main",
    workflow_ref: "pmwasim/bigBangEnv/.github/workflows/heartbeat.yml@refs/heads/main", ...overrides,
  };
  const h = enc({ alg: "RS256", kid: "k1", ...header });
  const p = enc(claims);
  const sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", privateKey, new TextEncoder().encode(`${h}.${p}`));
  return `${h}.${p}.${Buffer.from(sig).toString("base64url")}`;
}

// A genuine heartbeat token passes.
assert.equal((await verifyGithubOidc(await token(), env, now, jwks)).repository, "pmwasim/bigBangEnv");

// Every claim that matters is enforced.
for (const [bad, why] of [
  [{ repository: "someone/else" }, "repository"],
  [{ ref: "refs/heads/feature" }, "branch"],
  [{ workflow_ref: "pmwasim/bigBangEnv/.github/workflows/ci.yml@refs/heads/main" }, "workflow"],
  [{ workflow_ref: "pmwasim/bigBangEnv/.github/workflows/heartbeat.yml-other.yml@refs/heads/main" }, "workflow"],
  [{ workflow_ref: "pmwasim/bigBangEnv/.github/workflows/heartbeat.yml@refs/heads/feature" }, "workflow"],
  [{ aud: "other" }, "audience"],
  [{ exp: now - 1 }, "expired"],
  [{ iss: "https://evil.example" }, "issuer"],
]) {
  await assert.rejects(verifyGithubOidc(await token(bad), env, now, jwks), new RegExp(why));
}

// A tampered payload fails the signature.
const good = (await token()).split(".");
const forged = `${good[0]}.${enc({ repository: "pmwasim/bigBangEnv", aud: "bigbang-life" })}.${good[2]}`;
await assert.rejects(verifyGithubOidc(forged, env, now, jwks), /bad signature/);
await assert.rejects(verifyGithubOidc(await token({}, { alg: "none" }), env, now, jwks), /algorithm/);

// Without a valid token, /ingest refuses and stores nothing; the page escapes stored text.
const store = new Map();
const kv = { get: async (k) => store.get(k) ?? null, put: async (k, v) => { store.set(k, v); } };
const opts = { now: () => now, jwks };
const res = await worker.fetch(new Request("https://x/ingest", { method: "POST", body: "{}" }), { ...env, LIFE: kv });
assert.equal(res.status, 403);
assert.equal(store.size, 0);
store.set("latest", JSON.stringify({ received_at: "2026-12-13T14:00:00", status: { stage: "<script>x</script>" } }));
const html = await (await worker.fetch(new Request("https://x/"), { ...env, LIFE: kv })).text();
assert.ok(html.includes("&lt;script&gt;") && !html.includes("<script>x"));

// A signed heartbeat can post its status; the page shows what really happened.
store.clear();
const signed = async (path, init = {}) => handle(new Request(`https://x${path}`, {
  ...init, headers: { Authorization: `Bearer ${await token({ run_id: "42" })}`, ...(init.headers || {}) } }),
  { ...env, LIFE: kv }, opts);
assert.equal((await signed("/ingest", { method: "POST",
  body: JSON.stringify({ status: { issues_read: 3, issues_sorted: 2, wakes_lived: 5 } }) })).status, 200);
const page2 = await (await handle(new Request("https://x/"), { ...env, LIFE: kv }, opts)).text();
assert.ok(page2.includes("Issues read") && page2.includes("Issues sorted in its own notes"));
assert.ok(!page2.includes("Issues handled") && page2.includes("none yet"));

// The home backup: refused without a signed run, round-trips with one, keeps the one before.
const gz = (n) => new Uint8Array([0x1f, 0x8b, 8, 0, n]);
const unsigned = (init) => handle(new Request("https://x/ingest/home", init), { ...env, LIFE: kv }, opts);
assert.equal((await unsigned({ method: "POST", body: gz(1) })).status, 403);
assert.equal((await unsigned({ method: "GET" })).status, 403);
assert.ok(!store.has("home"));
assert.equal((await signed("/ingest/home", { method: "GET" })).status, 404);
assert.equal((await signed("/ingest/home", { method: "POST", body: "not gzip" })).status, 400);
assert.equal((await signed("/ingest/home", { method: "POST", body: gz(1) })).status, 200);
assert.equal((await signed("/ingest/home", { method: "POST", body: gz(2) })).status, 200);
const back = new Uint8Array(await (await signed("/ingest/home", { method: "GET" })).arrayBuffer());
assert.equal(back[4], 2);
assert.equal(new Uint8Array(store.get("home_prev"))[4], 1);
assert.equal(JSON.parse(store.get("home_meta")).run_id, "42");
const page3 = await (await handle(new Request("https://x/"), { ...env, LIFE: kv }, opts)).text();
assert.ok(page3.includes("Memory backup") && !page3.includes("none yet"));

// The pacemaker starts a wake only when the heart has missed one, and only with its token.
store.clear();
const calls = [];
const gh = async (url, init) => { calls.push({ url, init }); return new Response(null, { status: 204 }); };
const at = (secs) => ({ now: () => secs, fetch: gh });
assert.equal(await pacemaker({ ...env, LIFE: kv }, at(now)), "off: no dispatch token");
const penv = { ...env, LIFE: kv, GITHUB_DISPATCH_TOKEN: "t0k" };
store.set("latest", JSON.stringify({ received_at: new Date((now - 3600) * 1000).toISOString().slice(0, 19) }));
assert.equal(await pacemaker(penv, at(now)), "heart is beating");
assert.equal(calls.length, 0);
const late = now + 6 * 3600;  // the last wake is now seven hours old
assert.equal(await pacemaker(penv, at(late)), "paced");
assert.equal(calls.length, 1);
assert.ok(calls[0].url.endsWith("/repos/pmwasim/bigBangEnv/actions/workflows/heartbeat.yml/dispatches"));
assert.equal(JSON.parse(calls[0].init.body).ref, "main");
assert.equal(await pacemaker(penv, at(late + 1800)), "waiting for the paced wake");
assert.equal(calls.length, 1);
assert.equal(await pacemaker(penv, at(late + 3700)), "paced");  // still no wake an hour later: try again
assert.equal(calls.length, 2);
const page4 = await (await handle(new Request("https://x/"), penv, opts)).text();
assert.ok(page4.includes("Pacemaker") && page4.includes("paced"));
const page5 = await (await handle(new Request("https://x/"), { ...env, LIFE: kv }, opts)).text();
assert.ok(page5.includes("off: needs its GitHub key"));  // without the key the page says it is off

console.log("life-dashboard worker tests: ok");
