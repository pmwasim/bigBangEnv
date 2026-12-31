# Practice trial 1: result as it stands

**Recorded on 2026-12-31. Trial 1's rules (`practice-trial.md`) are unchanged; this page only records what happened.**

**Result: not passed. The trial ran out of issues before it could be judged.**

## What it did

From the life page data of 2026-12-31 15:27 UTC (heartbeat run 52990472549):

| | Value |
|---|---|
| Practice wakes | 21 |
| Scored wakes | 10 of the 28 needed |
| Issues scored | 133 |
| Right | 96.2% (late window of 7 wakes: 93.2%) |
| Keyword baseline | 66.2% |
| Always "bug" baseline | 68.4% |
| Sorted by learned reflexes | 0% (0 of 133) |
| Brain calls per issue | 1.0 |

## Why it stopped

Its pool was closed `pandas-dev/pandas` issues created on or after 2026-09-01 that carry exactly one
of the four mapped labels. Only about 140 such issues exist, and by 2026-12-29 the practice wakes
had used almost all of them. From then on most wakes found nothing new, so the count of scored
wakes stopped near 10 of 28. That limit came from the trial's design, not from the Body: the supply was never
counted before the trial started.

## What it showed

- The Body's free brain sorted real, unseen issues far better than both baselines.
- It grew no shortcuts at all from 133 real issues. Whether that is because 133 is too few, or
  because its two-word title signature rarely repeats in real titles, trial 1 cannot say.

Trial 1 is closed. Its deadline (2027-01-14) would have judged it a fail for having fewer than 16
scored wakes. A second and last trial follows under a new name, a new ADR and a fresh practice home.
