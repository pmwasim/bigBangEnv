# Practice trial 2 (the last one): can the Body learn real work?

**Written down on 2026-12-31, before the first trial 2 wake. These rules do not change during the trial.**
The same values live in `TRIALS["practice-2"]` in `src/bigbang/practice.py`; the code judges the trial.

Trial 1 (`practice-trial.md`, result in `practice-trial-1-result.md`) ran out of issues at 10 of 28
scored wakes. Trial 2 asks the same question with enough issues, and it is the last practice trial.

## What stays the same as trial 1

- The project (`pandas-dev/pandas`), the label map (`Bug` → bug, `Enhancement` → feature, `Docs` → docs,
  `Usage Question` → question), 20 new issues a wake, oldest first.
- The pass mark, all four checks and their numbers (below), 28 scored wakes, at least 16 by the
  deadline, and windows of 7 scored wakes, counted from trial 2's own start.
- Read only, free brains only (no Claude key), its own home, journal and count.

## What changes

- **Pool:** closed issues created from 2025-01-01 to 2026-08-31. Trial 1's pool began on 2026-09-01,
  so no issue trial 1 scored can appear in trial 2.
- **Supply, counted first:** that window holds 935 issues with exactly one mapped label (counted on
  2026-12-31 by the read-only survey, `scripts/practice_survey.py`). 28 scored wakes of 20 need 560,
  so the supply covers the trial with 375 to spare (1.7 times what it needs).
- **Home:** a fresh practice home (`.bigbang-practice-2`, cache `bigbang-practice2-`). Nothing carries
  over from trial 1.
- **Deadline:** 2027-01-21 00:00 UTC (three weeks, like trial 1).
- **Marking is exact about learning:** an issue counts as *learned* only when one of the Body's own
  learned reflexes fired for its title in that wake and gave its label. An issue sorted with no brain
  and no learned reflex (a quick keyword hint, or a hold when the Body was short of energy) is counted
  as *other*: it counts toward accuracy like every issue, but never as learning.

## Pass or fail (unchanged from trial 1)

"Early" is the first 7 scored wakes, "late" the last 7. It **passes** only if all four hold:

1. **It learned:** in the late wakes, at least 10% of issues were sorted by learned reflexes.
2. **Its shortcuts are right:** over the whole trial, at least 20 issues were sorted by learned reflexes
   and at least 70% of those were right.
3. **Not worse:** late accuracy is no more than 5 points below early accuracy.
4. **Useful:** late accuracy is at least as good as both baselines (the keyword rules, and always "bug")
   on the same late issues.

Anything else is a **fail**, and so is a trial with fewer than 16 scored wakes by the deadline.
A fail ends the practice trials. No rule or learning changes after the first trial 2 wake.
