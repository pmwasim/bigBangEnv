# ADR-0033: Life across wakes and the living brain

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

The Level 6 Body (the True Agent in `docs/origin`) needs continuous life: it should live for days, sleep, and wake leaner. Until now a Body lived only while a test or a long-running service ran, and its brain in the cloud fell back to keyword rules. The owner moved bigBangEnv off its home lab: it must live in Claude's cloud, free GitHub runs and the free Cloudflare plan, with no dependency on any particular machine or GPU, at zero budget except a Claude Console account capped at $5 a month.

Those hosts are short-lived. A GitHub run lasts minutes; a Claude cloud container is reclaimed when idle.

## Decision

1. **Life in wakes (`life.py`).** A Body lives in a *home* directory. Each wake restores it, lets it live a burst of ticks, saves it and appends one measured record to `life.json` (identity, soul, generation, age, mode, brain calls, reflex hits, energy, issues handled, and the per-wake deltas). The first wake is the birth. Any host that holds the home can wake the same Body; hosts can join and leave freely. `HOME/HALT` stops every wake (P1). The kernel never sees wall-clock time; the time of a wake is journal-only.
2. **The living brain (`living_brain.py`).** One ladder, cheapest first: answers remembered from dreams, Cloudflare Workers AI (free daily allowance), the local CPU model when present, Claude through the Console (Haiku, low effort, a per-month call cap, and asleep for the rest of the month once the account reports its spend limit with a `402 billing_error`), then reflex rules, which never fail. Remote and paid answers are cached, so a question is paid for once. Secrets come only from the environment.
3. **Dreams.** A question no brain could settle becomes a dream in `dreams/pending.jsonl`. A deeper thinker (a Claude session, or the owner) answers it with `bigbang dreams answer`; only an allowed label is accepted. The next wake remembers it. Dream text is WORLD input: classified, never obeyed.

## Consequences

- Continuity no longer depends on any machine. VM 300 or any other host is an optional extra host.
- "Wakes up leaner" becomes measurable across days: brain calls and energy per issue per wake.
- The Body is mortal (lifecycle max lifespan); across many wakes it can die and reproduce into the next generation. The journal follows the lineage.
- The paid brain cannot exceed the Console cap and stops asking once it is reached; the local cap (`BIGBANG_CLAUDE_MAX_CALLS`, default 300 a month) bounds it further.
