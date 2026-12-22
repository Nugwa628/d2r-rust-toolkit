# d2r-rust-toolkit: repository instructions

This repo (`d2r-rust-toolkit`; Python package and CLI `rustkit`) is a public, MIT-licensed toolkit for the 5andr0
Diablo II: Resurrected Rust stack (`d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`,
`d2r-mod-launcher`, `casc-reader-rs`). It serves both Track A (developing, testing, and operating mods on the Rust
stack) and Track B (porting existing D2RLoader mods to the Rust stack). This file is for working on the toolkit itself.
For mod or port consumers, see `.agents/skills/d2r-rust-toolkit/SKILL.md`.

## Layout
`rustkit/` (stdlib Python CLI), `knowledge/` (20 flat indexed pages), `docs/`, `status/` (`upstream-vs-fork.json`),
`templates/`, `tools/` (including `tools/check_public.py` and `tools/doctor.py`), `release/`, `hooks/`,
`.claude-plugin/`, `.agents/skills/` (14 compact skills), `examples/hosted-mod/`, `third_party/`, and `tests/`.

## Rules
1. **Never commit game files or AGPL code.** Extracted game tables, saves, dumps, screenshots, and Cargo `target/`
   stay out of git. Never copy code from `5andr0`'s AGPL-3.0 repos, `wasm-gate` (AGPL-3.0), `d2rAI-toolkit/assetkit`
   (BSD-3-AI), or All-Rights-Reserved community plugins; document, invoke, or write clean-room MIT wrappers instead.
2. **Tag upstream vs. fork provenance.** Every stack limit, flag, or behavior in `knowledge/` and `status/` must be
   marked `[UPSTREAM]` (`5andr0` `upstream/main`), `[FORK]` (fork branch only), or `[PR OPEN]` (open upstream PR),
   naming the verifying crate/file or run. Mark unverified work-in-progress items explicitly.
3. **Tests and checks before a PR:** run the targeted unit tests covering your change
   (`python3 -m unittest discover tests -p "test_<area>*.py"`). Run `python3 -m tools.context_budget`,
   `python3 -m tools.context_benchmark`, and `python3 -m tools.layout_ratchet` when skills, templates, or docs change,
   and `python3 tools/check_upstream_status.py` when `status/upstream-vs-fork.json` changes. Docs-only changes need no
   unit tests unless a test reads the changed file. Follow `.github/pull_request_template.md`: one topic per PR.
4. **Keep the repo public-clean.** No real names, personal emails, hosts, IPs, tokens, or local machine paths. Keep a
   private-words list outside the repo (`~/.d2r-modkit/private_terms.txt`, one word per line) and run
   `python3 tools/check_public.py --no-history` before every commit. Commit with a GitHub noreply identity.
5. **Working with agents:** one bug or feature per lane (own branch, own worktree, one PR); lanes never merge; a
   separate reviewer checks each PR (at most 2 fix cycles); the orchestrator squash-merges and never implements.
   Details: `docs/ai-workflow.md`.
6. **Offline checks first; muted Xvfb only when needed.** Prefer offline `unittest` and `cargo test` checks. Launch
   live `d2r-client` runs under muted headless Linux Vulkan `Xvfb` (`D2R_AUDIO=0`, `0` audio streams, clean process
   teardown) only when offline checks cannot answer a rendering, input, or runtime question.
7. **Ask the human before** anything public, paid, or destructive (publishing releases, changing repo visibility,
   force-pushing, deleting branches or saves, deploying servers, spending money, or touching a player install). Never
   ask for secrets in chat.

## Consumer guide
Standing instructions for mod and port repositories — toolkit discovery/pinning, Track A/B routing, data-before-code,
tier selection, upstream-vs-fork rules, and clean-room boundaries — live in `.agents/skills/d2r-rust-toolkit/SKILL.md`.
Keep it in step with this file whenever a shared rule changes.
