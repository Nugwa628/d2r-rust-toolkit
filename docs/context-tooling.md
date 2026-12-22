# Context Tooling

Run these commands from the `d2r-rust-toolkit` root (or pass `--root /path/to/d2r-rust-toolkit`). Load the relevant compact skill first for mandatory constraints, then pull only the knowledge or workflow sections your current task requires.

## 1. Retrieve Knowledge (`rustkit knowledge`)

```bash
# Search indexed sections across knowledge/**/*.md and docs/*.md
python3 -m rustkit knowledge search "PresentMode::Fifo" --limit 3 --format text

# Fetch one section by exact anchor, heading title, or unique heading substring
python3 -m rustkit knowledge get debugging-and-diagnostics --section "Failure-Class Triage Playbook" --format text

# Fetch a section from a workflow manual under docs/
python3 -m rustkit knowledge get docs/testing --section "Muted Linux Vulkan Xvfb" --format text

# Resume a paginated section
python3 -m rustkit knowledge get debugging-and-diagnostics --section "Diagnostics and Environment" --start-line 65 --format text
```

- **Index coverage:** `rustkit/knowledge.py` rebuilds an in-memory inverted index on every invocation over `knowledge/**/*.md` (recursive) and `docs/*.md` (top-level).
- **Cited excerpts:** Both default JSON and `--format text` emit the source path, anchor, 1-based inclusive line range, SHA-256 digest, top-of-file provenance lines, verbatim Markdown, and a `next_line` marker when truncated.
- **Byte budget & exit codes:** Default `--max-bytes` is `8000`. Exit `0` = match returned; `1` = no matching evidence within budget; `2` = invalid document path, ambiguous section name, or `--max-bytes` too small to fit the next line plus provenance.

## 2. Validate a Lane (`rustkit preflight` and `rustkit verify-lane`)

Copy the issue's literal scope and acceptance check names into a JSON manifest stored **outside** the git checkout. Paths are POSIX-relative to the mod repo root (trailing `/` for directories); glob wildcards (`*`, `?`, `[`) are rejected:

```json
{
  "issue": 42,
  "allowed_paths": ["mods/my-mod/", "changelog.d/"],
  "player_visible": true,
  "required_checks": ["validate", "cargo-test"]
}
```

### Before Starting Work (`preflight`)

Fetch `origin/<default_branch>` and verify prerequisites (read-only):

```bash
python3 -m rustkit preflight --project /path/to/mod-repo --issue 42 --manifest /tmp/issue-42.json
```

`preflight` checks `.d2r-project.toml` (`[project].repo`, `default_branch`, `[branches].ticket`, `keep`), `toolkit.version` pin alignment, clean toolkit checkout, branch name (`<ticket_prefix><issue>-<slug>`), non-stale base against local `origin/<default_branch>`, and that all committed, staged, unstaged, and untracked changes stay inside `allowed_paths`.

### At Delivery (`verify-lane`)

Export PR metadata with `gh pr view --repo <owner/repo> <pr> --json headRefOid,headRefName,baseRefName,state,body` (adding `"repository": "<owner/repo>"`), and write an evidence JSON bound to the final full commit SHA:

```json
{
  "head": "<final-full-commit-sha>",
  "checks": {
    "validate": {"status": "passed", "evidence": "0 errors, 0 warnings"},
    "cargo-test": {"status": "passed", "evidence": "cargo test -p my-crate: 48 passed, 0 failed"}
  }
}
```

Run delivery validation:

```bash
python3 -m rustkit verify-lane \
  --project /path/to/mod-repo \
  --issue 42 \
  --manifest /tmp/issue-42.json \
  --evidence /tmp/evidence-42.json \
  --pr /tmp/pr-42.json
```

`verify-lane` enforces a clean working tree, at least one commit ahead of base, a `changelog.d/*.md` fragment (and no direct `CHANGELOG.md` edit) when `player_visible` is true, final-head evidence for every required check, an `OPEN` PR matching branch/base/head/repository whose body opens with `Closes #42` or `Part of #42`, and a clean working-tree privacy scan (`tools/check_public.py --root <repo> --no-history`). Exit `0` = pass, `1` = policy violation, `2` = missing/malformed input or Python < 3.11 without `tomli`. Reviewers still independently verify that evidence is genuine.

## 3. Check Context Budgets (`tools/context_budget.py`)

```bash
python3 -m tools.context_budget                  # CI parity (requires tiktoken==0.12.0, o200k_base)
python3 -m tools.context_budget --allow-approx   # local deterministic stdlib estimator fallback
```

`tools/context_budget.py` enforces strict front-door token budgets and catches instruction drift:
- **Skill frontmatter description:** `<= 60` tokens (must be single-line YAML `description:`).
- **Skill bodies:** `<= 500` tokens for root router `.agents/skills/d2r-rust-toolkit/SKILL.md`; `<= 550` tokens for all other 13 domain skills.
- **Templates:** `templates/agents/AGENTS.md` (`500`), `templates/lane-prompt.md` (`350`), `templates/orchestrator-prompt.md` (`600`), `templates/handoff.md` (`600`), `templates/reviewer-prompt.md` (`300`).
- **Exceptions:** Any temporary override must live in `docs/context-budget-exceptions.json` with a non-empty `reason` and fails CI once the file drops back under budget (stale exception check).
- **Duplicate sentence linter:** Normalizes Markdown/whitespace and fails if any substantive sentence (`>= 10` words) is duplicated between front-door surfaces (skills/templates) or between a front-door surface and any manual in `knowledge/` or `docs/`.

## 4. Scripted Retrieval Benchmark (`tools/context_benchmark.py`)

```bash
python3 -m tools.context_benchmark                  # CI parity with tiktoken==0.12.0
python3 -m tools.context_benchmark --allow-approx   # local fallback
```

Reads `docs/context-benchmark-tasks.json` (Track A and Track B tasks), executes each task's scripted `rustkit.knowledge` reads in `--format text`, asserts every required evidence marker appears without truncation (`next_line is None`), and enforces a cumulative retrieval cap of **`<= 2,000` tokens** per task (plus optional per-task `max_consolidated_tokens`). Unlike `d2rAI-toolkit`'s older script, it carries zero hardcoded foreign git-history baselines.

## 5. Layout Ratchet (`tools/layout_ratchet.py`)

Stdlib-only repository hygiene library imported by tests/CI to prevent doc rot across tracked files (including `.md`, `.py`, `.rs`, `.toml`, `.sh`, `.ps1`, `.yml`, `.cpp`, `.h`):
- **`oversized_markdown`:** Flags tracked `.md` files exceeding `60,000` bytes (~15k tokens per full read; toolkit target is `<= 35 KB` for new pages).
- **`long_markdown_lines`:** Flags Markdown lines exceeding `2,000` bytes (keyed by content SHA-1 so edits elsewhere do not shift baseline keys).
- **`dangling_paths`:** Detects tracked repo paths in text/code that no longer exist on disk.
- **`unindexed_docs`:** Verifies every `.md` file under `docs/` is linked from `docs/README.md` (and similarly for `knowledge/README.md`).
- **`compare` / `prune` / `prune_file`:** Ratchets baselines so new violations fail immediately and fixed baseline entries must be pruned.
