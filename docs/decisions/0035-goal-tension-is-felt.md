# ADR-0035: Goal tension is felt

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

The Level 6 Body names four drives. Until now `goal_tension` was only a number in `body_report` (backlog sizes plus low-fuel deferrals). Nothing in the kernel felt it: urgency came from the signal queue alone, and a Body whose cells held unfinished work but had nothing new arriving counted as idle and fell asleep, holding that work until the world spoke again. A drive that steers nothing is a label, not a drive.

## Decision

1. **Cells release tension for held work.** A cell holding work it could not finish releases a `tension` gradient of 0.2 per held item each tick (`feel_tension` in `agent_cell.py`, and the shared `drain` helper). Gradients decay by 0.8 per tick, so tension settles at about one unit per held item and fades on its own once the work is done. Cells use the existing membrane call (`Context.emit_gradient`); no new power is granted.
2. **The kernel feels it.** `_update_hormones` sums the `tension` gradients (in sorted order, for determinism) into a new `tension` hormone. When the Body has at least `WAKE_FUEL` (30%) of its fuel, tension adds to urgency and, from `TENSION_TO_WAKE` (0.5) up, keeps the Body from counting as idle, so it does not sleep on unfinished work.
3. **A tired Body rests anyway.** Below `WAKE_FUEL`, tension neither raises urgency nor holds off sleep. The Body rests, regains fuel, and is pulled awake by its held work once rested. It cannot burn itself out chasing a backlog.

## Consequences

- One of the four drives now steers behaviour, with tests (`tests/test_goal_tension.py`): a calm Body still sleeps, a rested Body with held work stays awake, a tired one rests, and tension fades when the work is done.
- On today's caretaker workload the backlog drains within a wake, so measured behaviour is unchanged (same labels, brain calls and energy for 40 and 300 issues). The law matters when fuel runs low mid-work, which is when a living thing needs it.
- The other drives (epistemic coherence, metabolic efficiency, a safety margin) are still reported, not felt. Each gets the same treatment only when a test shows the Body needs it (P5).
