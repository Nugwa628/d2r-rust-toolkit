## What and why

<!-- One topic per pull request. State Track A, Track B, or Shared, what changed, and which issue it closes. -->

## How it was checked

- [ ] Targeted unit tests pass (`python3 -m unittest discover tests -p "test_<area>*.py"`), or docs-only
- [ ] `python3 tools/check_public.py --no-history` prints `OK` (hooks installed with `python3 tools/install_hooks.py`)
- [ ] `python3 tools/check_upstream_status.py` passes (if `status/upstream-vs-fork.json` changed)
- [ ] `python3 -m tools.context_budget`, `tools.context_benchmark`, and `tools.layout_ratchet` pass (if skills, templates, or docs changed)
- [ ] Offline checks sufficient, or muted Linux Vulkan `Xvfb` check (`D2R_AUDIO=0`) noted below

## Provenance and docs

- [ ] Every stack claim is tagged `[UPSTREAM]`, `[FORK]`, or `[PR OPEN]` with verifying crate/file or run
- [ ] Knowledge index, skills, `AGENTS.md`, and `README.md` updated where needed; relative links checked

## License and privacy

- [ ] Zero game files, extracted tables, saves, dumps, screenshots, or AI weights
- [ ] Zero code copied from AGPL-3.0 (`5andr0`, `wasm-gate`), BSD-3-AI (`assetkit`), or ARR repositories
- [ ] Zero real names, personal emails, live hosts/IPs, tokens, or local machine paths
