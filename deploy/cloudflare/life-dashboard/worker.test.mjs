// Run with: node deploy/cloudflare/life-dashboard/worker.test.mjs (tests/test_life_dashboard.py runs it).
import assert from "node:assert/strict";
import worker, { verifyGithubOidc } from "./worker.js";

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
const res = await worker.fetch(new Request("https://x/ingest", { method: "POST", body: "{}" }), { ...env, LIFE: kv });
assert.equal(res.status, 403);
assert.equal(store.size, 0);
store.set("latest", JSON.stringify({ received_at: "2026-12-13T14:00:00", status: { stage: "<script>x</script>" } }));
const html = await (await worker.fetch(new Request("https://x/"), { ...env, LIFE: kv })).text();
assert.ok(html.includes("&lt;script&gt;") && !html.includes("<script>x"));

console.log("life-dashboard worker tests: ok");
