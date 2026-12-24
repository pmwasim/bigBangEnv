# ADR-0043: Practice on someone else's sorted work

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

ADR-0042 made the Body's numbers honest, and they show it has almost nothing to do: its own repository
gave it 2 items in 11 days. A Body that never meets repeating work cannot show that it learns, so the
owner's real question (can this become a True Agent, or should it end?) cannot be answered from its life.

## Decision

1. A separate **practice Body** lives in its own home (`.bigbang-practice` in the heartbeat), with its own
   journal and cache. It wakes in the same heartbeat job, after the real Body, and never touches the real
   home, its count or its backup.
2. Each practice wake reads up to 20 closed issues of `pandas-dev/pandas` that its maintainers have
   already labelled, oldest first, through GitHub's public search API (GET only). Their labels become a
   hidden answer key stored outside the Body's senses; only id, title and body reach the Body, at WORLD
   trust like any stranger's words.
3. The practice step gets the free brains only. The Claude key is not passed to it.
4. The practice Body's brain is watched from outside: an issue sorted without a brain call, and not by a
   built-in rule, was sorted by a learned reflex. Each issue is marked right or wrong, by path, and
   against two non-learning baselines (the keyword rules, and always "bug").
5. The pass and fail rules are fixed before the first practice wake, in `docs/experiments/practice-trial.md`
   and `TRIAL` in `practice.py`, and the code delivers the verdict when the trial ends.

## Consequences

- The trial can fail. With the current two-word title signature, real issue titles may rarely repeat
  enough to grow reflexes; a fail then says so plainly instead of being tuned away mid-trial.
- The heartbeat run page shows the practice scorecard under its own heading, and the life page's data
  carries it as `practice`, apart from the life's own numbers.
- The other project is only read. Its text can never steer the Body or its tools: it is data to sort.
- A new trial, or any change to the learning it measures, needs a new ADR and a fresh practice home.
