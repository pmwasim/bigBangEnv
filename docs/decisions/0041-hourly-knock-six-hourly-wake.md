# ADR-0041: An hourly knock, a six-hourly wake

- **Status:** Accepted
- **Date:** 2026-12-16
- **Amends:** ADR-0040 (its context, not its decision)

## Context

ADR-0040 said GitHub's schedule had never started the heartbeat. That changed after it was written: GitHub delivered two scheduled runs, at 07:55 UTC on 2026-12-14 (for a 06:17 slot, 98 minutes late) and at 10:05 UTC on 2026-12-15. Both woke the same Body (same soul, wakes counted on), reported to the life page and backed up its home. So the schedule works, but between 06:17 on 2026-12-14 and 00:17 on 2026-12-16 it delivered 2 of 8 slots. GitHub documents that scheduled runs can be delayed or dropped under load.

The pacemaker (ADR-0040) would fill the gaps, but it needs a token that only the owner can create. The owner asked for a way that needs nothing from him.

## Decision

1. GitHub knocks every hour (`17 * * * *`) instead of every six hours, so a dropped knock costs about an hour, not six.
2. A small `gate` job runs first on every scheduled knock. Using the run's own `GITHUB_TOKEN` (*actions: read*, already granted), it finds the start time of the last run whose `wake` job really ran, whatever started it, and lets the `wake` job run only if that was at least 5 h 30 min ago. Otherwise the run ends in a few seconds with `wake` skipped.
3. A wake started by hand, by `repository_dispatch` or by the pacemaker is always due. If no past wake can be found, the knock is due (it fails toward living, not toward silence).
4. The kill switch still stops everything: both jobs skip when `BIGBANG_HALT` is `true`.
5. The pacemaker stays as it is. With its token it covers a long gap in GitHub's scheduler; without it, it stays off.

## Consequences

- The Body keeps its six-hour rhythm without any new credential. Each knock that is not due costs a few seconds of a free runner on this public repository.
- Rhythm is "about every six hours", not exact: the next wake comes at the first delivered knock at least 5 h 30 min after the last one.
- GitHub disables scheduled workflows in a public repository after 60 days with no activity. The heartbeat writes nothing to the repository, so it does not count as activity; regular development does. The pacemaker, once armed, does not depend on that rule.
