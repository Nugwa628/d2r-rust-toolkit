# Environment Doctor (`tools/doctor.py`)

`tools/doctor.py` checks what a contributor or agent needs from the toolkit and local environment for the specific work they plan to do. It uses the same lookup and pin rules as [`tools/toolkit_path.py`](toolkit-finder.md) (`D2R_RUST_TOOLKIT`, else sibling walk-up) so the doctor and downstream scripts always inspect the same checkout.

`tools/doctor.py` is **strictly read-only**: it never clones, moves, checks out, installs, or deletes any repository, game file, or cache.

## Quick Usage

```bash
# Default capability (docs): Python 3.9+, git, toolkit checkout, and toolkit.version pin
python3 /path/to/d2r-rust-toolkit/tools/doctor.py --project /path/to/mod-repo

# Check multiple capabilities at once
python3 /path/to/d2r-rust-toolkit/tools/doctor.py \
  --project /path/to/mod-repo \
  --capability rust --capability game --capability xvfb

# Check every capability and emit machine-readable JSON
python3 /path/to/d2r-rust-toolkit/tools/doctor.py --project /path/to/mod-repo --all --json
```

## Capabilities (`--capability`)

`--capability` is repeatable (default: `docs`). Every capability requires Python 3.9+, `git`, a valid `d2r-rust-toolkit` checkout, and a matching `toolkit.version` pin (when `toolkit.version` exists). Additional checks per capability:

| Capability | Typical Work | Checks Performed |
| --- | --- | --- |
| `docs` | Docs, issues, reviews, context checks | Baseline only (Python 3.9+, `git`, toolkit, pin). |
| `data` | TSV table editing, `rustkit validate` / `check-manifest` | Python stdlib data modules (`json`, `csv`, `pathlib`, `struct`). |
| `rust` | Building Rust stack crates and Wasm plugins | `rustc`, `cargo`, `rustup`, and installed `rustup` target `wasm32-unknown-unknown`. |
| `cross-win` | Cross-building Windows binaries from Linux | `clang`, `lld-link`, and either `cargo-xwin` or `cargo-zigbuild`. |
| `game` | Asset censuses, shader translation, live client runs | Read-only `D2R_GAME` (`.build.info` or `Data/data`), separate writable `D2R_GAME_FILES` cache (rejects pointing at `D2R_GAME`), and `dxbc-shader-translator` (via `D2R_TRANSLATOR` or `PATH`). |
| `xvfb` | Muted headless Linux Vulkan client runs | `Xvfb`, `xdotool`, ImageMagick `import`, and `pactl` (PulseAudio/PipeWire utils). |
| `realm` | Local multi-node QUIC + PostgreSQL 16 realm tests | PostgreSQL 16 `initdb` and `pg_ctl` (checked on `PG16_BIN` / `POSTGRESQL_BIN`, `PATH`, and standard PG16 bin dirs), plus `d2-gateway` (`D2_GATEWAY_BIN` or `PATH`) and `d2-server` (`D2_SERVER_BIN` or `PATH`). |
| `port` | Track B porting from an existing D2RLoader mod | Optional `D2R_PORT_SOURCE` (or `D2R_SOURCE_MOD`) directory check; stays `OPTIONAL` if unset, becomes `MISSING` if set to a non-existent path. |

## Interpreting Output and Exit Codes

Each check emits one line in human mode (or an object in `--json` under `"checks"`):

- **`OK: <item>`** — Requirement satisfied.
- **`MISSING: <item> - <fix>`** — Required by one of your requested `--capability` values (or baseline) and missing/misconfigured; prints the exact remediation command.
- **`OPTIONAL: <item> - <fix> (needed for: ...)`** — Not satisfied, but only needed by capabilities you did not request (or explicitly optional, such as an absent `toolkit.version` or unset `D2R_PORT_SOURCE`).

**Exit codes:** `0` when zero items are `MISSING`; `1` when one or more items are `MISSING`.

## Handling a `toolkit.version` Pin Mismatch

When the project has a `toolkit.version` file whose SHA does not match the found toolkit's `HEAD`, the doctor stops before running capability checks (since capability rules might differ on the pinned commit) and prints two copy-paste commands to create a detached pinned worktree without moving your shared toolkit checkout:

```bash
git -C "/path/to/d2r-rust-toolkit" worktree add --detach "/path/to/d2r-rust-toolkit-<sha12>" <full-sha>
export D2R_RUST_TOOLKIT="/path/to/d2r-rust-toolkit-<sha12>"
```

Run those two commands, then rerun `tools/doctor.py` in the same shell. Rerunning is idempotent and changes nothing on disk.

## JSON Output (`--json`)

`--json` prints a single JSON object containing:
- `ok` (`bool`), `project` (resolved path), `toolkit` (resolved path or `null`), `requested_capabilities` (sorted list), and `checks` (array of `{status, thing, capabilities, fix}`).

Unit tests live in `tests/test_doctor.py`.
