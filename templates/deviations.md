# Deviation list

Save as `docs/deviations.md`.

Every intentional or unavoidable difference between this Rust-stack mod/port and its baseline (`<source mod or
vanilla D2R 3.4>`). See [GLOSSARY.md](../GLOSSARY.md) for terminology. Features native to the `5andr0` Rust stack
that the source lacked are not deviations; unexpected regressions are bugs, not deviations.

Status values:

- **kept**: source behavior preserved exactly (recorded where D2R 3.4 or `5andr0` defaults would otherwise differ).
- **cut**: intentionally removed or retired (e.g., D2RLoader crash guards no longer needed on Rust source).
- **not yet**: pending implementation; **Work item** links the tracking issue/item.
- **approximated**: present, with a documented behavioral or visual difference from baseline.

Every row must include **Why** (citing a test, census, DRLG/golden run, or code path) and its **ADR / issue**.
Update a row's status in the same PR that closes or changes it. Check section row-count headers (`### Name (n)`)
with `python3 <toolkit>/tools/check_deviations.py docs/deviations.md`.

## Features and data

| Deviation | Status | Why | ADR / issue | Work item |
|---|---|---|---|---|
| `<what differs, in one line>` | `cut` | `<reason and verifying evidence>` | `<ADR 0001>` | |
| `<feature pending port>` | `not yet` | `<dependency or scope reason>` | `<#n>` | `<W3>` |
| `<behavior with documented delta>` | `approximated` | `<exact difference and proof>` | `<ADR 0002>` | |
| `<baseline behavior preserved>` | `kept` | `<why a reader might expect vanilla 3.4>` | | |

## Engine and server rules

Differences between legacy D2RLoader C++ hooks / classic 1.13c rules and `d2-server` / `d2r-engine` behavior:

| Deviation | Status | Why | ADR / issue | Work item |
|---|---|---|---|---|
| | | | | |

## Data rows and DRLG levels

Individual table rows (`<table: row id>`) or DRLG levels (`<level N>`) with known baseline deltas:

| Deviation | Status | Why | ADR / issue | Work item |
|---|---|---|---|---|
| | | | | |

## Gate patterns

Table-diff or DRLG-parity gate exemptions mapped verbatim to a **Deviation** row above so the ledger and automated
checks cannot drift.

| Deviation | Gate |
|---|---|
| `<what differs, in one line>` | `<table.row.column or drlg:level-N>` |
