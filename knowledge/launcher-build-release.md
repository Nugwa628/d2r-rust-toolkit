# Launcher, Build System, Signing, and Release Pipeline

> Scope: Track A | Status: `[UPSTREAM]` + `[FORK]` tagged per section | Baseline: 2026-12-22
> Covers: `d2r-mod-launcher`, Manifest v3, Cargo toolchains/profiles/cross-builds, guard scripts, Azure Artifact Signing, immutable Cloudflare CDN, and AGPL §13 compliance.

## 1. `d2r-mod-launcher` Architecture (5 Crates) `[FORK]`

AGPL-3.0-or-later standalone workspace (`rust-toolchain.toml` pins `channel = "stable"`):

1. **`launcher-core`:** Pure library — `brand`, `manifest`, `channel`, `plan`, `verify`, `http` (blocking `ureq 3.4.2` + `rustls`, zero Tokio runtime in launcher core/GUI), `download` (up to 8 threads), `confine`, `apply`, `selfupdate`, `sevenz` (hand-written 7z subset over `lzma-rust2`), `saves`, `state`, `datadir`, `detect`, `steam`, `auth`, `launch`, `play_win`, `play_linux`, `ops`.
2. **`launcher-cli`:** `d2r-mod-launcher-cli` console runner (`run(args) -> exit code`).
3. **`launcher-gui`:** Hand-written `winit` + `wgpu` (`dx12` Windows, `vulkan`/`gles` Unix) + `egui` painter (`painter.wgsl`). Windowed binary forwards `--cli ...` to `launcher-cli`. `build.rs` embeds `icon.ico` as **7 Windows PE `.rsrc` icon entries** (`RT_ICON` 1..6 + `RT_GROUP_ICON` 1). Hosts `Tab::Host` running `node-supervisor` on its own thread (outside the single-job GUI `Worker`), guarding `close_after_play` and draining cleanly on close.
4. **`node-supervisor`:** Discovers retail D2R + mods read-only from `launcher.json` (never acquires `launcher.lock`, allowing simultaneous Play + Host), stages a separate copy `<data>/node/d2-server(.exe)` so Windows `GAME_EXE_NAMES` never blocks `PLAY ONLINE`, manages local identity, canonical mod manifest SHA-256, `0xE6`+`0xE7` community auto-enrollment, reachability, and graceful drain.
5. **`node-host`:** Standalone community/operator game node binary (`Median-XL-2012-Server.exe` / `Median-XL-2012-Server`, GUI + `--headless`, also embeds 7 PE `.rsrc` icons). Accepts `--bundle PATH` or `--account NAME` (mutually exclusive). Passwords are **never** CLI flags — passed only via `--password-env VAR` (default `NODE_HOST_PASSWORD`, scrubbed before spawning `d2-server`) or `--password-stdin`.

### `LAUNCHER_BRAND` Prod-vs-Offline Trap

Brand resolution order: `--brand FILE` -> `LAUNCHER_BRAND_FILE` env -> `brand.json` beside executable -> compile-time embedded `LAUNCHER_BRAND` (default `brand.example.json`). Named file read failures are hard errors.
- **TRAP:** Repo-checked-in template `<mod-tools>/brand/launcher.json` omits the `"realm"` object, silently compiling an **offline-only** launcher! Production builds **must** set `LAUNCHER_BRAND=/path/to/brand-prod.json` (containing `realm.{name,host,port,rustGateway,d2r,quicOnly,caCert,spkiPins,defaultMode}`) and verify embedded brand strings post-build.
- **Play launch hygiene:** Online mode stages an owner-only CA copy at `<data>/realm/realm-ca-<16hex>.pem` (newest 4 kept). Offline mode on a realm brand writes atomic owner-only `--realm-preset <data>/realm/realm.json`. Both modes strip `D2R_REALM_{TRANSPORT,CA_CERT,PASSWORD,GAME_PASSWORD,SPKI_PINS,PRESET}` from the child environment. Retail D2R directories are strictly read-only (`is_protected_d2r_dir` blocks writing into them).

## 2. Manifest v3, Install Safety, and Self-Update `[FORK]`

### Manifest v3 Layout & Forbidden Content Rules

- **Static site paths:** `channels/<channel>.json` (`schemaVersion: 3`, <= `1 MiB`, optional `launcher: { "windows-x64", "linux-x64" }` block), `releases/<version>/release-manifest.json` (<= `64 MiB`), `releases/<version>/<archive>.7z`, `objects/<sha[0:2]>/<sha>`, `launcher/<version>/<file>`.
- **Closed launch schema:** `launch` accepts **only** `{ "rules": "d2r", "sharedStash": bool }` — zero CLI flags ever come from the network.
- **Forbidden content:** Refuses any path outside `client/`, any player data (`client/d2r-saves/`, `client/1.14d-saves/`, `client/mods/mods-state.json`, brand `playerData`), any binary (`.dll/.exe/.so/.dylib`) under `client/mods/`, any `openloader`/`d2rloader` segment, and any `.dll` not allowlisted by exact SHA-256 in brand `allowedDlls` (`dxcompiler.dll` only; **never** ship `dxil.dll`). Updates delete only files recorded in the prior install manifest; foreign files and saves are untouched.

### Descriptor-Relative `confine` Safety & Platform Bits

- **Unix (`confine/unix.rs`):** Holds root `OwnedFd` (`O_RDONLY | O_DIRECTORY | O_CLOEXEC`) and performs every walk/write/remove/rename via `openat(..., O_NOFOLLOW | O_DIRECTORY)`, `mkdirat`, `fstatat(..., AT_SYMLINK_NOFOLLOW)`, `unlinkat`, `renameat` (immune to symlink races). Explicitly sets **`0755` (`+x`)** on `client/{d2r-client,d2-server,dxbc-shader-translator}` on apply and before Play/Verify (self-healing `0644` installs that otherwise fail with `Permission denied (os error 13)`).
- **Windows (`confine/windows.rs`):** Holds every directory handle open **without `FILE_SHARE_DELETE`** (`FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT`), rejects `FILE_ATTRIBUTE_REPARSE_POINT (0x400)`, and confirms `GetFinalPathNameByHandleW` stays under `root_final`.
- Mutating operations serialize on exclusive `launcher.lock`.

### Decoupled SemVer and Opt-In Self-Update

- **Game releases:** Accept standard SemVer and prefixed pre-releases (`beta-1.0.0`, `alpha-1.0.0`, `rc-1.0.0`) where `beta-1.0.0 < 1.0.0`.
- **Launcher versions:** Independent strict SemVer (`1.0.0`, `1.0.1`, `1.1.0`), avoiding CDN churn on launcher binaries when only game binaries update.
- **Opt-in auto-update:** `settings.auto_update_launcher` defaults to **`false`** (manual update button remains available). Plaintext `http://` sites are skipped for automatic self-updates. Swap is atomic via confined `<exe>.download` -> SHA-256 verify -> rename `<exe>` to `<exe>.old` -> rename `<exe>.download` to `<exe>` (restoring `.old` on failure; `cleanup_old` removes `.old` next launch). On `schemaVersion != 3`, the `launcher` block is still extracted so old launchers can self-update.

## 3. Cargo Toolchains, Profiles, `sccache`, and Build Recipes

### Toolchain Pins & Profiles `[UPSTREAM]` + `[FORK]`

- **Pins:** `d2-proto`, `d2-gateway`, `d2-server`, `d2r-client`, `d2r-engine` pin `channel = "1.99.1"` (`profile = "minimal"`). `d2r-mod-launcher` pins `channel = "stable"` (for `x86_64-pc-windows-gnu` `cargo-zigbuild` checks); release MSVC cross-builds invoke `cargo +1.99.1`.
- **`sccache` & `CARGO_INCREMENTAL` trap:** `RUSTC_WRAPPER=sccache` caches non-incremental deps and passes incremental workspace crates through uncached. **Trap:** Exporting `CARGO_INCREMENTAL=0` in your shell overrides `iter` and `fastrelease` profiles.

| Workspace | Profile | Settings | Use For |
| --- | --- | --- | --- |
| `d2r-engine`, `d2r-client` | `release` | `opt-level=3`, `codegen-units=16`, crate-local ThinLTO, non-incremental | **Only** profile allowed for releases, `release_gate.py`, and benchmarks. |
| `d2r-engine`, `d2r-client` | `iter` | `inherits="release"`, `incremental=true`, `codegen-units=256`, `lto="off"` | Fast edit/build/test loop (~8x faster on `d2r-render` edits). |
| `d2r-engine` | `fastrelease` | `inherits="release"`, `incremental=true`, `codegen-units=256`, keeps ThinLTO | Mid-loop timing checks. |
| `d2-server` | `fast` | `inherits="release"`, `incremental=true`, `codegen-units=256`, `lto=false`, `debug=0` | Fast local server iteration. |
| `d2-gateway` | `iter` | `inherits="dev"`, `debug=0` | Fast gateway iteration. |
| `d2-proto` | `release` | `opt-level=2` | Library workspace. |

### Exact Build Commands

**Linux x64 native (`x86_64-unknown-linux-gnu`):**
```bash
cargo +1.99.1 build --release --features world,quic --bin d2r-client     # MUST include world!
cargo +1.99.1 build --release --features quic --bin d2-server
cargo +1.99.1 build --release --features quic --bin d2-gateway
cargo +1.99.1 build --release -p dxbc-shader-translator --bin dxbc-shader-translator
LAUNCHER_BRAND=/path/to/brand-prod.json cargo +1.99.1 build --release -p launcher-gui -p node-host
```

**Windows x64 native (`x86_64-pc-windows-msvc`):**
- `.cargo/config.toml` sets `-C target-feature=+crt-static` (required by `rusty_v8`); `d2r-client/build.rs` automatically passes `/STACK:67108864,4096`. Leave `vulkan` feature OFF (DX12 only on Windows); pass `--frozen --release --target x86_64-pc-windows-msvc` + `--remap-path-prefix` for release hygiene.

**Linux -> Windows x64 MSVC cross-build (`ring` + `quic` + `world`) `[FORK]`:**
Raw `$HOME/.cache/xwin` has mixed-case `.Lib` filenames that fail on case-sensitive Linux FS, and `ring` invokes `lib.exe`. Prepare a lowercase-symlinked `XWIN_DIR` and a `lib.exe -> /usr/bin/llvm-lib-19` shim on `PATH`, and use `-isystem` (never `/imsvc`):
```bash
export XWIN_DIR=/path/to/xwin-sdk-lowercase
export PATH="/path/to/tool-shims:$PATH"   # contains symlink: lib.exe -> /usr/bin/llvm-lib-19
export CC_x86_64_pc_windows_msvc=clang-19
export AR_x86_64_pc_windows_msvc=llvm-lib-19
export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER=lld-link-19
export CFLAGS_x86_64_pc_windows_msvc="-isystem $XWIN_DIR/crt/include -isystem $XWIN_DIR/sdk/include/ucrt -isystem $XWIN_DIR/sdk/include/um -isystem $XWIN_DIR/sdk/include/shared"
export RUSTFLAGS="-C target-feature=+crt-static -L native=$XWIN_DIR/crt/lib/x86_64 -L native=$XWIN_DIR/sdk/lib/um/x86_64 -L native=$XWIN_DIR/sdk/lib/ucrt/x86_64"
cargo +1.99.1 build --release --target x86_64-pc-windows-msvc --features world,quic --bin d2r-client
```
Quick Windows typecheck for `d2r-mod-launcher`: `cargo-zigbuild check --offline --workspace --target x86_64-pc-windows-gnu` (plain `cargo check` fails in `ring` without MinGW gcc).

**macOS status:** **Not supported** on fork branches (`d2r-client/build.rs` enables `cfg(d2r_world_host)` only for `windows || linux`).

## 4. Upstream Guard Scripts (`python3 -I`) `[UPSTREAM]` + `[FORK]`

| Script | Scope | What It Enforces |
| --- | --- | --- |
| `d2r-client/scripts/bevy_guard.py` | `[UPSTREAM]` | Blocks `bevy` / `bevy_*` in any `Cargo.lock`, `Cargo.toml`, patch, or non-comment Rust path across the stack. |
| `d2r-client/scripts/native_deps_guard.py` | `[UPSTREAM]` | Blocks native C/C++/asm builds: forbids `zstd*` (use `structured-zstd`), `mimalloc*` (use `rusty_alloc`), `blake3` (use `twox-hash`), `cc`/`cmake` build-deps, and `bitknit.cpp`. |
| `d2r-client/scripts/package_licences.py` | `[UPSTREAM]` | Runs `cargo metadata --locked --offline --filter-platform x86_64-pc-windows-msvc` to generate `licenses/`, `stage.json`, `MPL-2.0-SOURCE.txt`, `dxbc-shader-translator-source.zip`; fails closed if any GPL crate enters `d2r-client.exe` or `d2r-realm.exe`. |
| `d2r-client/scripts/release_privacy_guard.py` & `release_privacy.py` | `[UPSTREAM]` | Scans tracked text and whole compiled EXEs (UTF-8 + UTF-16LE) for user home paths and RFC 1918 / ULA `fc00::/7` addresses. |
| `d2r-client/tools/translator_source.py` | `[UPSTREAM]` | Keeps public `dxbc-shader-translator` repo in lockstep with `d2r-engine` and audits history. |
| `check_public.py` + `check_public.allow` | `[FORK]` | Pre-commit hook scanning staged diffs for personal paths, emails, hostnames, and IPv4 literals (dotted 4-part strings like `<ver>.7z` require explicit `check_public.allow` rules rather than `--no-verify`). |

## 5. Packaging, Azure Artifact Signing, Immutable CDN, and GitHub Releases `[FORK]`

### Packaging & Verification

- `package_release.py` emits `release-manifest.json` (schema 3), `channel-preview.json` (with `launcher` block), `SHA256SUMS`, `objects/<aa>/<sha>`, `<mod>-<version>.7z`, and `launcher/<launcher-ver>/*`. Refuses private keys/symlinks, strips saves/playerData, and omits `*-dev-menu` on `stable` unless explicitly flagged.
- `verify_package.py` checks schema 3 keys, hashes, forbidden content, `.7z` members (no symlinks/hardlinks/FIFOs), login brand (`--require-login-brand`), and asset lockfile (`--require-asset-lock`).

### Azure Artifact Signing (Linux & Windows)

- **Linux:** Pinned **Jsign 7.6** jar with `--storetype TRUSTEDSIGNING --keystore <region>.codesigning.azure.net --alias <account>/<profile> --alg SHA-256 --tsaurl http://timestamp.acs.microsoft.com --tsmode RFC3161 --storepass env:<TOKEN_VAR>` (token from `az account get-access-token --resource https://codesigning.azure.net [--tenant <tenant>]`; wrong region returns HTTP 403).
- **Windows:** Windows SDK `signtool.exe` (`>= 10.0.22621`) + pinned `Microsoft.ArtifactSigning.Client` `1.0.146` dlib (last version supporting .NET 8; `>= 1.0.147` requires .NET 10).
- **72-hour cert expiry:** Azure Artifact Signing issues short-lived 72-hour leaf certs; **RFC 3161 timestamping is mandatory** and cert thumbprints must never be pinned.
- **Three mandatory post-sign checks:**
  1. `same_program(unsigned, signed)` — byte-identical outside PE checksum, security directory, alignment padding, and Authenticode blob.
  2. **`osslsigncode 2.16` verify** against an augmented CA bundle containing Microsoft's two public roots (`Microsoft Identity Verification Root Certificate Authority 2020` + `Microsoft Root Certificate Authority 2010`, absent from default Linux `/etc/ssl/certs/ca-certificates.crt`) -> `exit 0`, valid SHA-256 digest, chain, publisher `CN`/`O`, and RFC 3161 timestamp.
  3. **Post-sign PE `.rsrc` icon verify:** `llvm-readobj-19 --coff-resources <exe>` confirms `Total Number of Resources: 7` on both Launcher and Server EXEs.

### Immutable Cloudflare CDN Protocol

- **Immutable paths (`Cache-Control: public, max-age=3600`) — NEVER overwrite in place:**
  - `releases/<version>/<mod>-<version>.7z`, `release-manifest.json`, `SHA256SUMS`
  - `launcher/<launcher-ver>/<Launcher|Server>{.exe,.exe.sha256,-<ver>-win.7z,}`
  - Overwriting a live versioned path causes 1-hour Cloudflare stale-hash mismatches against revalidated `channels/*.json`. Always bump to a fresh version; rollback is a single atomic rewrite of `channels/*.json`.
- **Upload order:** Upload all immutable `releases/` and `launcher/` paths first -> upload mutable `channels/{stable,test}.json` (`Cache-Control: no-cache`) **LAST** via atomic `.part` -> rename -> touch `.sync/wanted` -> confirm `.sync/status.json` reaches `result: "ok"` with `deleted: 0` -> verify live HTTPS SHA-256s and `d2r-mod-launcher --cli status --json`.
- **Delta `objects/` note:** `objects/<aa>/<sha>` is not yet uploaded on live CDN; installs/updates fetch the full `.7z` archive (~297 MiB).

### GitHub Latest Asset Matrix & AGPL §13 Source Offer

- **GitHub Release assets:** Attach **only** signed Windows Launcher and Server deliverables (`.exe`, `.exe.sha256`, `-<ver>-win.7z`). **Never** attach the ~297–310 MiB game `.7z`, any `*-staging.7z` duplicate, `objects/`, or unsigned Linux ELFs (served from CDN). Mark production beta releases **`--latest`** (not `--prerelease`) so they rank above archived legacy releases.
- **AGPL-3.0-or-later §13 compliance:** Every release notes file links exact commit SHAs for all AGPL fork repos (`d2r-client`, `d2r-engine`, `d2-server`, `d2-gateway`, `d2-proto`, `launcher/` with `LICENSE` + `NOTICE.md`) plus the GPL-3.0 `dxbc-shader-translator` source offer. Keep repo-local `user.name`/`user.email` configured on every repo, and never run `git push --all` or `--mirror` on repos with local backup refs.
