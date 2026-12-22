# <Topic, as a question or noun phrase>

Save as `docs/research/<topic>.md` on branch `research/<topic>` (one research branch per ticket). Keep the branch
until the owner reads the findings. Research answers a question and chooses nothing; decisions belong in an ADR
(`templates/ADR.md`).

Ticket: `<#n>`, part of `<#parent>`.
Question: `<one- or two-sentence question, plus what is explicitly out of scope>`.
Read on: `<YYYY-MM-DD>`.
Stack baseline: `d2-proto@<SHA>`, `d2-server@<SHA>`, `d2r-engine@<SHA>`, `d2r-client@<SHA>`, `d2-gateway@<SHA>`
(`[UPSTREAM]` vs `[FORK]`).

## Sources

Pin every inspected source by commit SHA (repos) or SHA-256 (external binaries/docs). Use repo-relative paths,
never local machine paths.

| Source | Pin | Provenance | Notes |
|---|---|---|---|
| `<repo>:<path>` | `<commit sha>` | `[UPSTREAM]` / `[FORK]` | `<what was inspected>` |
| `<external doc or asset>` | `sha256:<hash>` | `<origin>` | `<why this version>` |

## Evidence labels

Tag every claim with how it was established:

- **[code]** verified directly in Rust/Python/config source at the pinned commit.
- **[data]** read from game or mod tables/manifests.
- **[doc]** stated in documentation or issue thread, not independently verified in code.
- **[test]** verified by an offline `cargo test`, `unittest`, census, or `wasm-gate` run.
- **[live]** observed in a muted Linux Vulkan `Xvfb` or local realm run (cite log/artifact).
- **[inferred]** deduced from other labelled claims (name them).

Note what was executed vs inspected statically.

## Short answer

Three to six bullets: the direct answer, the smallest tier that works (Tier 1 -> 2 -> 3 -> engine PR), and the
largest remaining unknown.

## Findings

One subsection per sub-question with exact crate paths, symbols, flags, and evidence labels.

## Options

| Option | Tier / Scope | Rough LOC | Upstream vs Fork | Risk | Evidence |
|---|---|---|---|---|---|
| `<A>` | `<Tier 1/2/3/PR>` | `~300` | `[UPSTREAM]` / `[FORK]` | `<main risk>` | `<labels>` |
| `<B>` | | | | | |

**No choice made.** Record the chosen option in an ADR once the owner decides.

## Unverified

Every material claim not backed by **[test]** or **[live]**, with the exact check that settles it:

| Claim | Label | Settling check |
|---|---|---|
| `<claim>` | `[code]` | `<exact cargo test / headless / muted Xvfb command and expected output>` |

## Follow-ups

`<Issues to file; owner decisions needed.>`
