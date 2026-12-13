# ADR-0034: Senses and the GitHub heartbeat

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

ADR-0033 gave the Body life across wakes and a brain that works in the cloud. Two things were still missing for it to live on its own: something real to sense between wakes, and a host that wakes it on a schedule without depending on any machine of the owner's.

## Decision

1. **Senses (`senses.py`).** A sense reads the outside world and leaves plain files in the home's `senses/` folder. The Host feeds them to the kernel at WORLD trust, like any stranger's words. A sense never raises trust and never acts. The first sense is sight of a GitHub repository's open issues through the REST API: pull requests are left out, bodies are trimmed to 8,000 characters, and only issues the home has not seen are written (`senses/issues/<number>.json`). It writes nothing back to GitHub.
2. **The heartbeat (`.github/workflows/heartbeat.yml`).** A scheduled workflow (every six hours, plus manual and `repository_dispatch` wakes) restores the home, senses this repository, applies any committed dream answers (`life/dream-answers.jsonl`), lives one wake on the `living` brain, saves the home and uploads the journal and pending dreams. The job's token is read-only (`contents: read`, `issues: read`). One wake runs at a time.
3. **Memory between wakes is the Actions cache.** The home is saved under a new key each run and restored from the newest. It holds no secrets: the Body's state, its trace and cached answers about public issues.
4. **Kill switch.** The repository variable `BIGBANG_HALT=true` skips every wake (P1), on top of `HOME/HALT` from ADR-0033.

## Consequences

- The Body lives on free GitHub runs with no machine of the owner's involved. Brains are optional secrets; with none, it lives on reflex rules and writes dreams.
- The Actions cache is evicted after 7 days without use and is limited in size. The six-hourly wake keeps it warm; a durable home (for example a private repository the owner creates) can replace it later without changing the Body.
- Caches of the default branch can be read by workflows from pull requests, including forks. That is acceptable only because the home holds no secrets; any future secret must never be written into the home.
- GitHub disables schedules in public repositories after 60 days without repository activity; a manual run re-enables it.
- Acting on the world (labelling or closing real issues) is not part of this decision. The Body proposes in its own ledger only, until the owner grants more.

## Addendum (2026-12-13): pain and newest first

- Issues are read newest first, so a backlog longer than the page limit never hides new issues; older ones already in the home stay there.
- A failed workflow run in the same repository is a second sense, pain: it becomes a symptom with an id in `[1.5e9, 2.1e9)`, far above any issue number, so it never collides with a real issue. Its text (workflow, branch, short commit, first line of the commit message) is WORLD input like any issue. If this sense fails, the issues already seen still count. The heartbeat token gains `actions: read` for it.
