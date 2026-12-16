# ADR-0040: The pacemaker

- **Status:** Accepted; context amended by ADR-0041 (GitHub's schedule does fire, but only for some slots)
- **Date:** 2026-12-14

## Context

The heartbeat workflow has run every time it was started by hand, but GitHub's own schedule (`17 */6 * * *`) has never started it: no scheduled run exists in the repository's history, including the 18:17 UTC slot on 2026-12-13 and the 00:17 UTC slot on 2026-12-14. GitHub documents that scheduled runs can be delayed or dropped, and its forum shows schedules that stop firing with no change on the user's side; the suggested resync (a push to the default branch) did not help here (pushes landed at 23:00 and 00:43). A Body that only lives when someone starts it by hand does not live on its own.

## Decision

1. Keep GitHub's schedule as the first heart.
2. Add a pacemaker to the life page Worker: a Cloudflare Cron Trigger every 30 minutes (free). If the last wake reached the page more than 6 h 15 min ago, it starts the heartbeat through GitHub's `workflow_dispatch` API on `main`. After pacing it waits an hour for that wake to land before trying again. While the heart beats on time it does nothing.
3. The dispatch needs a credential. It is a fine-grained GitHub token for this one repository with only *Actions: Read and write*, stored as the Worker secret `GITHUB_DISPATCH_TOKEN` by the owner. It can start workflows; it cannot read or change code. Without it the pacemaker is off and the page shows that.
4. The page shows the pacemaker's last action, so a skipped beat is visible.

## Consequences

- The Body's life no longer depends on GitHub's scheduler alone. A dispatched wake carries the same OIDC identity (`heartbeat.yml` on `main`), so the page and the memory backup accept it.
- Cost stays at zero: 48 small checks a day on the free Workers plan, a GitHub API call only when a beat is missed.
- If GitHub's schedule starts working, the pacemaker stays idle.
- The token expires; when it does, dispatches are refused and the page shows the refusal.
