# <Decision, as a short statement>

Save as `docs/adr/NNNN-<slug>.md`. `NNNN` is the next free four-digit number, never reused; the slug is lowercase
with hyphens. One decision per record. Keep it under one page; link deeper analysis to a research note
(`templates/research.md`).

Status: `<proposed | accepted | superseded by ADR NNNN | rejected>`
Date: `<YYYY-MM-DD>`
Decided by: `<owner | orchestrator (if delegated)>`
Issue: `<#n>`
Provenance impact: `<[UPSTREAM] | [FORK] | [PR OPEN] | mod-only>`

## Context

What forced a decision: the technical constraint, observed facts (with code/run evidence or research doc link),
and what breaks if nothing is decided.

## Considered Options

- **`<Option A>`**: mechanism, rough LOC cost, upstream/fork coupling, and risks.
- **`<Option B>`**: mechanism, rough LOC cost, upstream/fork coupling, and risks.
- **`<Do nothing>`**: include when keeping current behavior is a real option.

## Decision

The chosen option in one or two present-tense sentences ("We target `d2r34-extended` with `classic-113c` rules."),
followed by the core reason in one or two sentences.

## Consequences

What becomes easier, what becomes harder, what files/tests/CI checks change, and whether this creates fork debt
relative to `5andr0` `upstream/main`. Name concrete follow-up issues.

## Amendments

Append later changes chronologically (newest last) with date and issue number. Never rewrite earlier sections to
hide original reasoning. To reverse a decision, set Status to `superseded by ADR NNNN` and write the new ADR.

- `<YYYY-MM-DD> (#n): <what changed and why>`

---

Notes (delete before saving):

- Rows in `docs/deviations.md` cite their ADR as `(ADR 0007)` or `decided in #n` until recorded.
- Only the owner (or explicit written delegation) sets Status to `accepted`.
