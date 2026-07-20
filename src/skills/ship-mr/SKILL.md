---
name: ship-mr
description: Ship a change end-to-end as a GitLab MR against a target branch (staging by default; develop/production also supported), in any repo. Branch off the target, run full CI locally, fix self-introduced failures, push, open MR to target assigned to benedict, confirm pipeline green before reporting done. Use when the user says "ship this", "/ship-mr", "/ship-mr develop", "open an MR", or asks to take a change from code to merged MR.
---

# Ship MR

End-to-end MR workflow. Target branch = first arg (e.g. `develop`, `production`), default `staging` if omitted. Valid targets: `staging`, `develop`, `production`. Follow in order.

1. **Branch off target** — `git fetch origin`, branch from `origin/<target>` (never local). Consolidate related cross-repo work into as few MRs as possible.
2. **Run full CI locally** — run the repo's suite (Kurrant repos: see CLAUDE.md "Kurrant cross-repo CI policy"; other repos: use whatever lint/test/build commands the repo defines). Distinguish self-introduced failures from pre-existing flaky/order-dependent specs. Fix your own; report the flakes.
3. **Push + open MR** — push with `-u`, open MR targeting `<target>`, assign to `@benedict`, flags default OFF in production unless told otherwise.
4. **Confirm green** — poll remote pipeline (`glab ci status -b <branch>`) until state == `success`. Verify deploy state from remote only. Only then report done.
5. **Commit to open MR → comment summary** — any time commits push to branch w/ already-open MR, post commit summary as MR comment (`glab mr note <MR> -m "..."` or `gitlab-commit-summary` skill). Never tag/mention any name (no `@user`) in comment.
