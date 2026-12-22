# Orchestrator handoff: <MOD NAME>, <YYYY-MM-DD>

> Push as the sole file (`HANDOFF.md`) on an orphan branch `handoff/orchestrator-<YYYY-MM-DD>`:
> `git switch --orphan handoff/orchestrator-<date>`, commit with noreply identity, push. Never merge or delete this
> branch. Keep under one page: pointers, not copies. Remove these instructions before committing. Zero secrets,
> personal names, or emails.

## State
- Repo `<owner>/<repo>`, default branch at `<SHA>`, released game `<GAME_VER>` / launcher `<LAUNCHER_VER>`, toolkit pin `<SHA>`.
- Stack baseline: `d2-proto@<SHA>`, `d2-server@<SHA>`, `d2r-engine@<SHA>`, `d2r-client@<SHA>`, `d2-gateway@<SHA>`.
- Phase: `<from docs/PLAN.md>`. Last owner direction: `<DATE, summary>`.

## Active lanes
| Lane | Role | Issue / PR | Branch / Worktree | State |
|---|---|---|---|---|
| `<name>` | implementer / reviewer | `#<n>` / `#<pr>` | `ticket/<n>-<slug>` | `<status, cycle 0/1/2>` |

## Waiting
- Owner approvals needed: `<release / deploy / upstream PR / ADR, since date>`.
- Blocked items: `<issue, dependency, or live check>`.
- Escalated after fix cycle 2: `#<n>`.

## Next (ordered)
1. `<Next job with issue number and rough LOC>`
2. `<Second job>`
3. `<Third job>`

## Critical notes
- Unrecorded decisions: `<decision + reason; file ADR next>`.
- Traps hit this session: `<root cause, not symptom>`.
- Cleanup queue: `<worktrees, stale target/ dirs, local backup refs to keep out of push>`.
