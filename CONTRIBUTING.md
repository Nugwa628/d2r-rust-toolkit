# Contributing to d2r-rust-toolkit

Thanks for helping. The highest-value contributions are **code-verified engine facts** (tagged `[UPSTREAM]`, `[FORK]`,
or `[PR OPEN]`), **knowledge base fixes**, **compact skills**, **stdlib Python tooling**, and **reproducible bug
reports**.

## Ground rules

1. **No game files or AGPL code.** Never commit Blizzard game files, extracted tables, saves, dumps, screenshots, or
   code copied from `5andr0`'s AGPL-3.0 repositories, `wasm-gate` (AGPL-3.0), `d2rAI-toolkit/assetkit` (BSD-3-AI), or
   All-Rights-Reserved plugins. Document or invoke them cleanly from MIT wrappers.
2. **No private data.** No real names, personal emails, hostnames, live IPs, tokens, or local machine paths. Commit
   with a GitHub noreply identity (*Settings → Emails → Keep my email address private*).
3. **Verify and tag provenance.** Every stack fact must cite the verifying crate/file, command, or test run and clearly
   state whether it holds on `[UPSTREAM]` (`5andr0` `upstream/main`), `[FORK]`, or `[PR OPEN]`. Update
   [`status/upstream-vs-fork.json`](status/upstream-vs-fork.json) when upstream PR states change.
4. **Data before code, smallest tier first.** Document Tier 1 data/overlay solutions before Tier 2 Wasm plugins, and
   Tier 2 Wasm plugins before Tier 3 Rust builtins or engine changes.

## Set up

```bash
git clone https://github.com/Nugwa628/d2r-rust-toolkit.git
cd d2r-rust-toolkit
python3 tools/install_hooks.py          # installs pre-commit, commit-msg, and pre-push privacy hooks
python3 tools/doctor.py                 # checks local Python, git, Rust, and optional stack prerequisites
```

Optional but recommended: keep a personal private-words list outside the repo at `~/.d2r-modkit/private_terms.txt`
(one word per line) or point `D2RAI_PRIVATE_TERMS` at it so `tools/check_public.py` catches sensitive terms too.

## Before you open a pull request

```bash
python3 -m unittest discover tests -p "test_<area>*.py"   # targeted tests for your change
python3 tools/check_public.py --no-history                # must print OK
python3 tools/check_upstream_status.py                    # if status/upstream-vs-fork.json changed
python3 -m tools.context_budget                           # if skills or templates changed
python3 -m tools.context_benchmark                        # if skills or knowledge changed
python3 -m tools.layout_ratchet                           # if Markdown docs or paths changed
```

- The full `unittest` suite is optional locally; CI runs everything on push and PR. Docs-only changes need no unit
  tests unless a test reads the changed file.
- New Python code must stay **Python 3.9+ stdlib-only** (except optional `tiktoken` in `tools/context_budget.py`) with
  `unittest` coverage in `tests/`.
- Keep skills compact: single-line description `<= 60` tokens, body `<= 500` tokens (`d2r-rust-toolkit`) or `<= 550`
  tokens (all other skills), and zero `>= 10`-word sentences duplicated from `knowledge/` or `docs/`.
- One topic per pull request. Fill in [`.github/pull_request_template.md`](.github/pull_request_template.md).

## Style

- **Docs & knowledge:** plain English, concrete symbols/commands/error strings, Markdown files `<= 60 KB`, flat layout
  under [`knowledge/`](knowledge/README.md) with every page indexed in `knowledge/README.md`.
- **Placeholders:** always use generic placeholders (`realm.example.com`, `cdn.example.com`, `<hub-host>`, `192.0.2.10`,
  `/path/to/d2r-rust-toolkit`) instead of real infrastructure or user paths.
- **Sizing:** estimate scope in rough lines of code (LOC), not time.

## Reporting bugs

Use the issue templates under `.github/ISSUE_TEMPLATE/`. Scrub usernames, paths, tokens, and real hostnames from logs
before posting.

## License

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
