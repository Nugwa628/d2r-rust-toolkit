# Agent contract

## Start
Locate d2r-rust-toolkit (D2R_RUST_TOOLKIT or sibling dir); obey toolkit.version. Read .d2r-project.toml, .agents/skills/d2r-rust-toolkit/SKILL.md, the assigned issue, and docs/agents/domain.md first. Load only needed skills: d2r-rust-conventions (tracker: docs/agents/issue-tracker.md, labels: triage-labels.md), Track A/B skills via d2r-rust-toolkit, routing via d2r-rust-orchestrator. Query `python3 -m rustkit knowledge get|search --format text` by heading.

## Non-negotiable
- Never commit game files, tables, saves, dumps, screenshots, Cargo target/, or AGPL code into MIT repos. Run tools/check_public.py --no-history before every commit; keep private terms outside git.
- Never log, echo, commit, or request secrets. Ask the owner before public, paid, or destructive actions.
- Prefer offline tests; run live d2r-client only via muted Vulkan Xvfb (D2R_AUDIO=0, D2R_AUDIO_OFFLINE=44100, pactl 0-stream proof, clean teardown).
- One topic, scoped files, branch/worktree, and PR per lane. Lanes never merge, push to default branches, or deploy; an independent reviewer checks (max 2 cycles) and the orchestrator squash-merges. Stop launched processes before ending a turn.

## Deliver
Run targeted tests and rustkit check-manifest (docs-only skips code tests unless read by a test). Add player-visible changelog.d/ fragments; never hand-edit CHANGELOG.md. Report PR URL, head SHA, checks/limits, files, and risks.
