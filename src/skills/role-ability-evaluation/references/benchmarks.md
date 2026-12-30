# Published engineering figures

Checked: 24 December 2026, on the primary page unless marked. Check again after 3 months.

| Measure | Figure | Source | Watch out |
|---|---|---|---|
| Merged PRs per developer per week | 2.6 / 1.9 / 1.3 = top 10% / 30% / 60% of organizations | [LinearB AI productivity gap](https://linearb.io/resources/ai-engineering-productivity-gap), 83,000 developers, 253 orgs, Feb–May 2026 | Organization average, includes people who code little |
| Same, older data set | 2.0 / 1.2 / 0.66 | [LinearB 2026 benchmarks](https://assets.linearb.io/image/upload/v1765300694/resources/LinearB_2026_Software_Engineering_Benchmarks_Report.pdf), 8.1M PRs, 4,813 teams | Different sample; do not mix with the row above |
| Rework rate (changes to code under 21 days old) | <3% elite, 3–5% good, 6–8% fair, >8% needs focus | LinearB 2026 benchmarks | Exact formula not published |
| PR size, 75th percentile | <100, 100–155, 156–228, >228 lines | LinearB 2026 benchmarks | |
| AI-assisted PR size | 96 median, 408 at P75 | [LinearB library](https://linearb.io/library/engineering-benchmarks-and-research) | |
| Cycle time, code to production | <25 h elite, 25–72 good, 73–161 fair | LinearB 2026 benchmarks | Includes deploy; not the same as time to merge into staging |
| Claude actions per prompt | about 10 average; 5 novice, 12 expert | [Anthropic expertise study](https://www.anthropic.com/research/claude-code-expertise), about 400,000 sessions, Oct 2025–Apr 2026 | Average, not median |
| Prompts per session | about 4 | Anthropic expertise study | |
| Verified success | 15% novice, 28–33% intermediate and up | Anthropic expertise study | Rated by a classifier; do not estimate the user's own rate |
| Full auto-approve | about 20% of sessions for new users, over 40% by 750 sessions | [Anthropic agent autonomy](https://www.anthropic.com/research/measuring-agent-autonomy), Feb 2026 | Sessions, not prompts |
| Turns interrupted | 5% new, about 9% experienced | Anthropic agent autonomy | |
| Claude Code cost | about $13 per active day; 90% of users under $30 | [Claude Code costs](https://code.claude.com/docs/en/costs) | Enterprise users; no sample or price basis given |
| Teams running evals | 87% | [LangChain State of Agent Engineering](https://langchain.com/state-of-agent-engineering), 1,106 responses, Nov–Dec 2026 | People who chose to answer; teams building agents |
| PRs merged without review | up 31.3% from low to high AI adoption; bugs per developer up 54% | [Faros 2026](https://pages.faros.ai/hubfs/AI_Engineering_Report_2026_The_Acceleration_Whiplash_Faros.pdf), 22,000 developers | A change, not a level; a pattern, not a cause |

Not usable last time: JetBrains 2026 agent surveys (pages refused automated reading), DORA 2026 (no published distribution found).
The Anthropic rows describe Claude Code only. Do not apply them to Codex, DeepSeek or OpenCode.
