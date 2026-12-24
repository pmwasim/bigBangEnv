# ADR-0042: An honest count, and pain that heals

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

By 2026-12-23 the life page said the True Agent had read and sorted 12 issues over 28 wakes, at the same cost every working day (1 brain call and 4.638 energy per issue) and never "leaner". Its backed-up home showed what really happened:

1. Its counters stopped moving on 2026-12-13. It sorted 2 items in its second wake and nothing since.
2. Those 2 items were old failed CI runs, both fixed weeks earlier and one on a deleted branch. The pain sense listed any recent failed run, so a fixed failure never stopped hurting.
3. The Body ages and is reborn every 4 or 5 wakes (6 generations so far). A rebirth keeps the same Body, soul and counters, but `life.py` treated each new generation as a fresh Body, so each rebirth counted the whole history again: 2 items times 6 generations made the 12.
4. The myelin cell compared issue bodies with Python's `hash()`, which changes every process. A Body that sleeps between wakes could not reliably recognise a body it had seen before.

The learning machinery itself works. A real 12-wake run, one process per wake as on GitHub, with 4 new issues a wake of recurring kinds, compiled its first reflex in wake 9: brain calls per issue fell from 1.0 to 0.75 and energy per issue from 9.0 to 7.5. On `main` the same run reported 40 issues and 38 brain calls for its rebirth wake (wake 10), where 4 and 3 is true.

## Decision

1. A wake's work is the growth of the Body's counters since the wake before, whatever its generation. Only a new soul (a new birth) starts counting from zero. Journals written before this (`counting` below 2) are recounted from their vitals when read.
2. Pain heals: only the newest finished run of each workflow on each branch counts, and only on a branch that still exists. A failure that a later run fixed, or one on a deleted branch, is no longer felt.
3. The myelin cell compares bodies with the same stable digest the reflex already uses for signatures.

## Consequences

- The life page tells the truth: 2 items read and sorted in its whole life so far, and "leaner" stays unanswered until there is a second day with work.
- With no open issues and nothing failing, the Body has nothing to do and rests. It cannot learn from a world that gives it nothing that repeats; feeding it real, recurring work is a separate decision.
- Older wakes' per-wake numbers are recounted from vitals; lifetime totals are rebuilt from the wakes kept.
- The same audit found the agentic crew (`bigbang crew`, the `agentic-crew` workflow) reporting all six of its stages as real while each did nothing but echo its task text. Following ADR-0039, a crew task with no runner, and a manager sign-off over such tasks, now report as simulated.
