# Domain docs

## Before exploring

Single-context layout (paths from `[project].glossary` and `[project].adr_dir` in `.d2r-project.toml`):

- `GLOSSARY.md` at the repo root defines project vocabulary.
- `docs/adr/` holds architecture decision records.

Read the glossary and the ADRs relevant to the work. If absent, proceed silently.

## Vocabulary

Use glossary terms in issue titles, proposals, hypotheses, and tests. Keep `[UPSTREAM]` vs `[FORK]` provenance
explicit when referring to `5andr0` stack capabilities. When a needed concept is missing, refine the wording or
note the gap.

## Decisions

Name any proposal that contradicts an existing ADR, with its identifier and the reason to reconsider it.
