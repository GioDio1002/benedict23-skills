# AI skills by role

| Skill | What it does |
|---|---|
| `role-ability-evaluation` | Scores your own work for a role and level, from local files, repositories and work samples |
| `role-usage-review` | Reviews your tokens, cost, models, effort and habits for that role (Claude Code, Codex, DeepSeek Harness, OpenCode) |

**Roles:** full-stack, software, AI, data, platform and QA engineer, designer, product manager. Other titles use the nearest one.
**Levels:** junior, mid, senior, staff, principal, lead, manager.

## Install

Copy both folders, side by side, into your agent's skills folder, then open a new session:

| Agent | Folder | Start it |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `/role-ability-evaluation senior designer` |
| Codex | `~/.agents/skills/` | `$role-ability-evaluation senior designer` |
| DeepSeek Harness | `.agents/skills/` in your project | Ask for "role-ability-evaluation" by name |
| Other agents | Any folder | "Read role-ability-evaluation/SKILL.md and follow it" |

## Needs

Python 3.11 or later. Git for full engineering results. DeepSeek Harness logs need Python 3.14 or the `zstd` command. Optional: `weasyprint` for PDF (without it you get an HTML page to print) and `pdftoppm` for previews.

## How the score works

- Each role has its own weights. A higher level shifts weight from output to planning, mentoring and influence. The weights are the author's judgement; edit `role-usage-review/scripts/roles.json` before you start, then leave them alone.
- Tokens get one at-a-glance chart with two answers: is the spend good value, and are tokens used sparingly? Right and green always mean good. It sets the spend against finished work from GitLab, GitHub or a task list (CSV), so someone with more work is not marked down for spending more. Amounts alone are never scored.
- Both charts show "about top N%" for your role and level in the top right corner. It is a guess, not a statistic.
- Both skills cover the last 60 days unless you name another period.
- 50 means typical for that role and level. The same work scores lower at a higher level.
- An area counts only if it was measured or you showed the work. With under 60% of the weight checked, there is no total.
- "About top N%" is a guess from a fixed scale, not a statistic. Published figures by role are few, and most are self-reported surveys.

## Know before you run

- Use it on your own work, to follow your own progress. Not for comparing people, performance reviews, pay or hiring.
- Local analysis works offline. Optional GitHub and GitLab modes query the authorized account via their CLIs. **Your agent does send what it reads to its model provider.** Remove customer data and other people's names from samples, and check that this is allowed.
- Read a report before you share it.
- Cost is at public list price, checked 24 December 2026, not your bill.

## Private setup

Copy both directories from `src/skills/`. Use Python 3.11+ and a fresh local
directory outside repositories and cloud sync. Set the following in Bash
before following the examples. Replace the installation path if needed.

```bash
umask 077
SKILL="$HOME/.agents/skills/role-usage-review"
E="$SKILL/scripts"
TMP=$(mktemp -d) || exit 1
mkdir -m 700 reports || exit 1
```

For ability reviews set SKILL to the sibling role-ability-evaluation folder.
Keep E pointing at the usage scripts. Use only trusted local repositories,
explicitly scoped logs and sanitized samples. Reports can still reveal dates,
models and activity patterns. Delete temporary data and previews after review.
The Python scripts need no external packages. Optional tools include zstd
for compressed logs on older Python, WeasyPrint for PDF, pdftoppm for
previews and Git for history. Use local CSV to avoid network queries.
