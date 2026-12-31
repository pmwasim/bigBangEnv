# Operations runbook

Everything below uses the `bigbang` CLI (`pip install -e .`, or `python -m bigbang`).

## State directory

| File | Purpose |
|---|---|
| `config.json` | Organism configuration, written on first boot and reused on resume |
| `snapshot.json` | Last kernel snapshot (saved every 10 ticks and on exit) |
| `host.json` | Pending issues, ingested files, command cursor |
| `ledger.json` | The external world (labels, open/closed) |
| `trace.jsonl` | Append-only trace across all sessions |
| `HALT` | Kill switch: if present, the organism stops at the next tick |

## Inputs and trust boundary

- **Issues:** `*.json` files in `--issues DIR` (`{"id": int, "title": str, "body": str}`), read in filename order, at most `issues_per_tick` (3) per tick. Always **WORLD** trust.
- **Owner commands:** lines in `--commands FILE` (`close N`, `reopen N`, `label N <label>`). Always **OWNER** trust. *Whoever can write this file is the owner*; protect it with filesystem permissions.

- **HTTP services (Observatory, SharedWorld):** reading is open; every write (`POST`) needs the write token once a service listens beyond `127.0.0.1`. Set `BIGBANG_WRITE_TOKEN` (or `--write-token`); clients (`WorldClient`, the Observatory page) send it as `Authorization: Bearer <token>`. A public bind with no token refuses to start; `--insecure-open-door` is for a trusted lab network only. The systemd units read the token from `/etc/bigbang/gate.env` (`BIGBANG_WRITE_TOKEN=...`, mode 0600).

## Everyday commands

```bash
bigbang run --state S --issues I --commands C --ticks 50    # boot (refuses to overwrite)
bigbang run --state S --issues I --commands C --resume --forever --interval 1   # daemon
bigbang status --state S                                    # tick, fuel, dormant/quarantined, counts
bigbang trace --state S --event blocked --event quarantine  # filtered trace
bigbang trace --state S --tail 20
bigbang halt --state S --reason "maintenance"               # kill switch (works on a running daemon)
bigbang revive --state S reasoner --refuel 100 --clear-halt # release a cell / clear a halt
bigbang replay --state S                                    # verify a single-session trace reproduces
bigbang eval --out docs/EVALUATION.md                       # M1 exit-criteria suite
```

### Choosing a brain (no budget needed)

| `--brain` | What runs | Cost |
|---|---|---|
| `rule` (default) | Keyword rules | Free |
| `free` | Local model (cached), then rules | Free: CPU time only |
| `local` | Local model only | Free: CPU time only |
| `cascade --claude-max-calls N` | Local model, then Claude capped at N calls in total, then rules | At most N Claude calls, ever, for this state dir |
| `claude` | Claude only, uncapped | Paid; avoid without a budget |
| `offline` | Nothing (simulates an outage) | Free |

Set up the free local model once:

```bash
pip install -e ".[local]"          # builds llama.cpp for this machine's CPU (a few minutes)
# Shipping the build to other machines (CI caches, containers)? Build it portable instead:
#   CMAKE_ARGS="-DGGML_NATIVE=OFF" pip install --no-cache-dir -e ".[local]"
bigbang model pull                 # Qwen2.5-1.5B q4_k_m, 1.1 GB, sha256-verified
bigbang model list
bigbang run --state S --issues I --brain free --ticks 100
```

Answers from `free` and `cascade` are recorded in `S/answers.jsonl` and never asked twice. Claude spending is recorded in `S/claude-spend.json`; the cap holds across restarts. `--model qwen2.5-0.5b` picks the smaller, faster, less accurate model.

## Life across wakes (the True Agent's heartbeat)

A Body can live in short wakes on any host that holds its home directory:

```bash
bigbang life wake --home ./home --ticks 60 --brain living --host my-laptop   # first wake = birth
bigbang life status --home ./home                                            # age, wakes, per-day cost, leaner?
bigbang dreams list --home ./home                                            # questions it could not settle
bigbang dreams answer --home ./home --key <key> --label bug --summary "..."  # remembered next wake
touch ./home/HALT                                                            # stops every future wake
```

The `living` brain uses what the host offers, cheapest first, reading secrets only from the environment: `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` (Workers AI, free daily allowance), the local model if pulled, `ANTHROPIC_API_KEY` (Claude Haiku, capped by `BIGBANG_CLAUDE_MAX_CALLS` per month and asleep for the month once the account's spend limit is reached), then reflex rules. See ADR-0033.

Senses let the world in between wakes, read-only and at WORLD trust:

```bash
bigbang senses github --home ./home --repo owner/name    # new open issues and failed builds -> home/senses/issues/
bigbang dreams import --home ./home --file answers.jsonl # apply {key, label, summary} lines
```

On GitHub, `.github/workflows/heartbeat.yml` does this about every six hours (GitHub knocks hourly and a small gate lets it wake only when its last wake is at least 5 h 30 min old, ADR-0041): restore the home from the Actions cache, sense this repository (open issues, newest first, and failed workflow runs as symptoms), import `life/dream-answers.jsonl` if present, wake on the `living` brain, save the home, upload the journal and pending dreams. Brains are optional Actions secrets (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `ANTHROPIC_API_KEY`). Set the repository variable `BIGBANG_HALT` to `true` to stop it. See ADR-0034.

The swarm can do one real piece of work: `bigbang swarm --mode release --real-tests --repo .` makes the `test` stage run `python -m pytest -q` and pass only when the suite does; every other stage still says it is simulated (ADR-0039).

`life status` groups wakes by UTC day (brain calls and energy per issue handled) and sets `leaner` to true once the latest working day costs less per issue than the first. The heartbeat writes it to each run's summary page.

After the real wake, the same job wakes a separate practice Body (ADR-0043): `bigbang practice wake --home .bigbang-practice-2 --brain living` reads up to 20 already-labelled closed issues of `pandas-dev/pandas` (read-only; trial 2 since 2026-12-31, ADR-0044), hides the labels, lets the practice Body sort them on the free brains only, and marks its work against the hidden labels and two baselines that never learn. `bigbang practice status` prints the scorecard. The practice Body has its own home, journal and cache and is never counted in the life. The pass and fail rules are in `docs/experiments/practice-trial-2.md` (trial 1: `practice-trial.md` and its result).

The heartbeat also posts the life status to the Cloudflare life dashboard (`deploy/cloudflare/life-dashboard/`), proving itself with a GitHub OIDC token instead of a shared secret. It posts to the owner's dashboard by default; the repository variable `BIGBANG_DASHBOARD_URL` overrides the address. See ADR-0037.

## Incident playbook

| Symptom (`status` / `trace`) | Meaning | Action |
|---|---|---|
| A cell has `quarantined: true`; `quarantine` event with an error | The cell raised; its tick was rolled back | Fix the bug, then `revive` it |
| A cell has `dormant: true` | Out of energy | Raise `regen`, or `revive --refuel N` |
| `defense.mode = lockdown`; many `hold` events | Rate limit hit; all actions paused for `lockdown_ttl` | Nothing is lost: paused actions resume after the lockdown at Defense's sustained rate. Find the noisy source in `trace --event emit` |
| `motor.expired` above 0 | An action stayed paused longer than Motor's `patience` | Check its `outcome.*:expired` report and re-issue it if it is still wanted |
| Many `blocked` events | Low-trust data tried to reach a protected topic | Expected under attack; check the senders |
| `reasoner.outages` rising | Brain unavailable | The organism degrades to `needs-human`; check credentials/network |
| `replay` prints MISMATCH | Non-determinism, or a multi-session trace | Expected after resume/revive or with `--brain claude` |

## End-to-end walkthrough

`examples/caretaker/operate.sh` boots an organism on the sample data, replays it, resumes it as a daemon, feeds it a new issue live, halts it with the kill switch, revives it, and prints the ledger. CI runs it on every push.
