# <MOD NAME> Glossary

Canonical vocabulary for this project. Define what each term **is** (one or two sentences), not how it is
implemented. Use these words in issues, PRs, code, and docs; avoid synonyms listed under _Avoid_.

## Language

**`<Mod name>`**:
`<What the mod is, in one sentence.>`
_Avoid_: `<ambiguous nicknames or internal codenames>`

**`[UPSTREAM]` / `[FORK]` / `[PR OPEN]`**:
Provenance tags marking whether a `5andr0` Rust-stack behavior exists on `5andr0` `upstream/main`, only on a mod
fork branch, or in an open upstream pull request.
_Avoid_: "supported" without saying which branch

**`DataProfile`**:
The table, stat-width, level-cap, and save-format schema (`legacy-114d`, `d2r34-vanilla`, or `d2r34-extended`).
Decoupled from `GameRules` on fork branches.
_Avoid_: conflating data layout with combat rules

**`GameRules`**:
The server combat and gameplay rule set (`legacy-114d`, `d2r34`, or `classic-113c`).
_Avoid_: calling rulesets "profiles"

**Tier 1 / Tier 2 / Tier 3**:
The three Rust-stack mod extension tiers: Tier 1 declarative `mod.toml` patches/overlays, Tier 2 sandboxed `wasmi`
Wasm plugins (`d2r-mod-sdk`), and Tier 3 compiled-in Rust `ModPlugin` builtins.
_Avoid_: calling a Wasm module a "native plugin" or a Tier 3 builtin a "script"

**Lane**:
One scoped bug or feature worked in its own branch, worktree, and PR. Lanes never merge; an independent reviewer
checks each PR and the orchestrator squash-merges.
_Avoid_: multi-topic mega-branches

**Deviation**:
An intentional or unavoidable difference from the baseline mod or vanilla 3.4, tracked with rationale and ADR/issue
in `docs/deviations.md`.
_Avoid_: "temporary hack", "exception"

**`<Project term>`**:
`<Definition.>`
_Avoid_: `<words not to use>`

## Relationships

- A `DataProfile` governs save version and wire stat widths (`9-bit` vs `10-bit`); `GameRules` governs server math.
- A Tier 3 fork server builtin activates only when both `builtin_plugin` and `[config.<name>] enabled = true` are set.
- Each Deviation row in `docs/deviations.md` cites one ADR or deciding issue.

## Flagged ambiguities

- **"build"**: distinguish **game build** (`95032` retail D2R data build) from **Cargo build** (`--release` vs
  `iter` profile) and **mod export** (`export` output).
- **"manifest"**: distinguish **`mod.toml`** (`ModManifest`) from **`release-manifest.json`** (launcher manifest v3).
