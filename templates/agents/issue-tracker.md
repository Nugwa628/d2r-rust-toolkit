# Issue tracker: GitHub

Issues and specs live in this repository's GitHub Issues (`[project].repo` in `.d2r-project.toml`). Use `gh`.

Before creating anything, verify the destination with `gh repo view --json nameWithOwner`: it must match
`[project].repo`. File issues only there.

## Operations

- Create: `gh issue create --title "..." --body-file <file>` (use a file with real newlines for multi-line bodies).
- Read: `gh issue view <number> --json number,title,body,labels,comments`.
- List: `gh issue list --state open`; filter with `--label`.
- Comment: `gh issue comment <number> --body-file <file>`.
- Labels: `gh issue edit <number> --add-label "..." --remove-label "..."`.
- Close: post the explanation first (separate comment), then `gh issue close <number>`.
- Note: if `gh pr edit` hits a GraphQL `projectCards` error on older repos, update PR titles/bodies via
  `gh api -X PATCH repos/<owner>/<repo>/pulls/<n>`.

## Sub-issues and blockers

Link through the API, not only in text. A `Part of #n` line or comment alone does not create the link.

- Sub-issue: `gh issue create --parent <parent> ...` or `gh issue edit <parent> --add-sub-issue <child>` (`gh` 2.94+).
  Older `gh`: `gh api -X POST repos/<owner>/<repo>/issues/<parent>/sub_issues -F sub_issue_id=<child-db-id>`.
- Blocker: `gh issue edit <child> --add-blocked-by <blocker>`.
  Older `gh`: `gh api -X POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`.
- `<db-id>` is the numeric **database id**, not `#number` or `node_id`:
  `gh api repos/<owner>/<repo>/issues/<n> --jq .id`.
- When the API is unavailable, put `Part of #<parent>` and `Blocked by: #<n>` at the top of the body and list
  children in the parent's task list. A ticket is unblocked once every blocker is closed.

## Pull requests link their issue

Every PR body opens with the issue it solves: `Closes #<n>` when merging finishes it, `Part of #<n>` when it does
not. Open an issue first if none exists.

## Pull requests as a triage surface

**PRs as a request surface: no.** (Mirrors `[issues].prs_are_triage_surface`. When `true`, PRs use the same triage
labels via `gh pr view --comments`, `gh pr diff`, `gh pr comment`, `gh pr edit`, `gh pr close`.)

GitHub shares one number space across issues and PRs, so a bare `#42` may be either: check `gh pr view 42`, then
`gh issue view 42`.
