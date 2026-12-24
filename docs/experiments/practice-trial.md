# Practice trial 1: can the Body learn real work?

**Written down on 2026-12-24, before the first practice wake. These rules do not change during the trial.**
The same values live in `TRIAL` in `src/bigbang/practice.py`; the code judges the trial, not a person.

## The question

The Body's own repository gives it almost nothing to do (2 items between 2026-12-13 and 2026-12-24), so
nobody can tell whether it learns. This trial gives a separate practice Body a steady stream of real
issues that a busy project's maintainers have already sorted, keeps their labels hidden from it, and
marks its work. It answers one question: **does it get cheaper at real work without getting it wrong?**

## The practice ground

- Project: `pandas-dev/pandas` (busy, and its maintainers label issue types).
- Issues: closed issues created on or after 2026-09-01, oldest first, 20 new ones per practice wake.
- Answer key: the maintainers' labels, mapped onto the Body's labels: `Bug` → bug, `Enhancement` →
  feature, `Docs` → docs, `Usage Question` → question. An issue whose labels map to none of these, or to
  more than one, is never shown.
- Read only: GET requests to GitHub's public search API, nothing else. Nothing is posted, labelled or
  opened on that project. Its issue text is untrusted and reaches the Body only through its senses.
- Brains: the free ones only (Workers AI, the local model if present, rules). The Claude key is never
  given to the practice step, so the trial cannot touch the $5 budget.
- Workers AI allowance: at most 20 questions a wake and about 4 wakes a day; with GLM-4.7-Flash
  (5,500 neurons per million input tokens, 36,400 per million output tokens) and replies capped at
  1,024 tokens, that is at most about 3,000 of the free 10,000 neurons a day.
- Its own home, journal and count. The real life page never counts practice work.

## How each issue is marked

For every issue the practice Body sorts:

- **right or wrong**: its label against the maintainers' answer;
- **how it got there**: *brain* (it asked a brain, including a cached answer), *instinct* (a built-in
  rule such as a `[bug]` prefix; not learning), or *learned* (a reflex it grew itself, with no brain asked);
- **two baselines that never learn**, on the same issue: the keyword rule brain, and always saying "bug".

## When it ends

After 28 practice wakes that scored at least one issue, or at 2027-01-14 00:00 UTC, whichever comes first.

## Pass or fail

"Early" is the first 7 scored wakes, "late" the last 7. It **passes** only if all four hold:

1. **It learned:** in the late wakes, at least 10% of issues were sorted by learned reflexes.
2. **Its shortcuts are right:** over the whole trial, at least 20 issues were sorted by learned reflexes
   and at least 70% of those were right.
3. **Not worse:** late accuracy is no more than 5 points below early accuracy.
4. **Useful:** late accuracy is at least as good as both baselines on the same late issues.

Anything else is a **fail**, and so is a trial with fewer than 16 scored wakes by the deadline.

A fail is an answer, not a bug to fix mid-trial. Changing the learning or these rules means a new trial
with a new name, a new ADR and a fresh practice home.
