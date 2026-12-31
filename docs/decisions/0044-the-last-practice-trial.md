# ADR-0044: The last practice trial

- **Status:** Accepted
- **Date:** 2026-12-31
- **Builds on:** ADR-0043

## Context

Practice trial 1 (ADR-0043) stopped at 10 of its 28 scored wakes: its pool, `pandas-dev/pandas`
issues created since 2026-09-01, held only about 140 sorted issues. In those 133 issues the Body was
96% right against the maintainers' labels and grew no learned shortcuts. The owner chose one last
trial, with the same pass mark, on enough issues; a fail ends the practice trials.

A replay before trial 2 also showed that trial 1's marking could count as "learned" an issue the Body
sorted with no brain for another reason (a quick keyword hint, or a hold when short of energy). That
never happened in trial 1's real wakes (0 learned), but a fair trial must not be able to pass that way.

## Decision

1. Trial 2 (`practice-2`) keeps trial 1's project, label map, 20 issues a wake, pass mark, four checks,
   28 scored wakes, minimum of 16 and windows of 7, counted from its own start, and adds a deadline
   of 2027-01-21.
2. Its pool is closed issues created 2025-01-01 to 2026-08-31. That window ends before trial 1's pool
   began, so no issue trial 1 scored can return. The read-only survey counted 935 sorted issues there,
   against the 560 the trial needs.
3. It lives in a fresh practice home with its own cache key. Trial 1's home and record are left as they are.
4. An issue counts as learned only when a learned reflex of the Body fired for its title in that wake
   with the label it was given; any other brainless sorting counts as "other".
5. Before trial 2 was switched on, a calibration replay on a separate window (2024 issues) ran the
   real Body and its real learning with an oracle brain, to check that a pass is possible at all
   (`docs/experiments/practice-trial-2.md`).

## Consequences

- The life page data keeps its `practice` field, now holding trial 2 (`practice.trial` is `practice-2`).
- Trial 1's code values stay in `TRIALS["practice-1"]`, unchanged.
- A fail of trial 2 is reported as it is; halting or removing anything is the owner's decision.
