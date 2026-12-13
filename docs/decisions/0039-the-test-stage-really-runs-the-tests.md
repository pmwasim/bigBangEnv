# ADR-0039: The swarm's test stage really runs the tests

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

ADR-0036 made simulated swarm stages say so. Every stage was still simulated, so the swarm did no real work. The first stage worth making real is `test`: running the test suite is cheap, deterministic, needs no model and no budget, and its result (pass or fail with a count) is easy to check.

## Decision

1. `make_test_stage_handler(root)` is a real worker for the `test` stage. It runs `python -m pytest -q` in `root`, passes only on exit code 0, and reports the suite's last line (for example "250 passed in 19.06s"). On failure it reports the failing count, so the debug-retry loop and blocked downstream stages behave as they do for any failed stage.
2. `bigbang swarm --real-tests [--repo PATH]` attaches it. Without the flag the stage stays simulated and says so.
3. A test run inside a test run is refused (the child runs with `BIGBANG_SWARM_TEST_RUNNING=1`), so a suite that exercises the swarm cannot recurse.
4. It is opt-in rather than the default, so that existing callers (the Observatory, crews, the test suite itself) do not start running a full suite they did not ask for.

## Consequences

- `stages_real` now names `test` when a caller asks for real tests, and a red suite stops `release` from running.
- Other stages stay simulated until each gets a worker of its own (P5).
