# Release and Hosting Runbook

Practical manual for cutting, signing, verifying, and publishing releases on the 5andr0 D2R Rust stack (`d2r-mod-launcher`, `d2r-client`, `d2-server`, `d2-gateway`). For crate/manifest v3 internals, see [`knowledge/launcher-build-release.md`](../knowledge/launcher-build-release.md); for realm operations, see [`knowledge/realm-multinode-ops.md`](../knowledge/realm-multinode-ops.md).

**Approval gate:** Publishing releases, uploading CDN artifacts, creating tags, deploying servers, or altering repository visibility requires explicit human owner approval before execution.

## 1. Pre-Release Identity, Privacy, and Checkout Freeze

1. **Freeze the release checkout:** Record the exact release commit SHA across every participating repo before starting. Never switch branches, rebase, or merge inside the checkout running a release build.
2. **Audit git commit identities before pushing or stamping manifests:**
   ```bash
   bash /path/to/d2r-rust-toolkit/tools/audit_repo_identities.sh /path/to/repo1 /path/to/repo2
   ```
   Verifies repo-local `user.email` is set to a GitHub noreply address, confirms zero personal emails appear in `upstream/main..HEAD`, and warns against `git push --all` / `--mirror` if `refs/backup/*` exists. Complete any history email rewrite *before* stamping SHAs into `release-manifest.json`.
3. **Run the privacy scan across every repo:**
   ```bash
   python3 /path/to/d2r-rust-toolkit/tools/check_public.py --root /path/to/repo --no-history
   ```
4. **Verify credits and notices:** Confirm `[[credits]]`, `LICENSE`, and `NOTICE` accurately attribute upstream authors (`5andr0`, original mod creators, community plugin authors, and clean-room ports).

## 2. Decoupled Versioning and `changelog.d/` Folding

Keep **game release versions** (`beta-1.0.0`, `beta-1.0.1`, `beta-1.0.2`, served under `releases/<ver>/...`) decoupled from **launcher SemVer** (`1.0.0`, `1.0.1`, `1.1.0`, served under `launcher/<semver>/...`). Channel pointers (`channels/stable.json`, `channels/test.json`) reference both independently so launcher hotfixes never force a 300 MiB game re-download and vice versa.

Fold player-facing PR fragments from `changelog.d/` into `CHANGELOG.md` without manual editing:

```bash
python3 /path/to/d2r-rust-toolkit/release/changelog.py fold --root . --version beta-1.0.2
```

## 3. Production `LAUNCHER_BRAND` Build Gate

**Critical trap:** Repo-default `brand/launcher.json` omits the `"realm"` block, causing `launcher-core/src/brand.rs` to compile an **offline-only** binary silently.

Always pass the production brand config containing `realm.example.com:6112`, `quicOnly: true`, SPKI pin, and `caCert` when building `launcher-gui` and `node-host`:

```bash
LAUNCHER_BRAND=/path/to/private-ops/brand-prod.json \
  cargo +1.99.1 build --release -p launcher-gui -p node-host
```

For Windows cross-builds from Linux, use `cargo-xwin` + LLVM-19 (`clang`, `lld-link`, `lib.exe` shim) and verify `0` `AutoVsync` matches if your fork enforces strict `PresentMode::Fifo`. For Linux launcher payloads, ensure native binaries (`client/d2r-client`, `client/d2-server`, `client/dxbc-shader-translator`) install with `0755` permissions (never `0644`, which causes `Permission denied (os error 13)`).

## 4. Code Signing, PE `.rsrc` Icons, and Binary Verification

Windows release binaries (`launcher-gui` and standalone `node-host` / server `.exe`) require Authenticode signing and embedded PE icon resources:

1. **Azure Artifact Signing + RFC 3161 timestamp:** Azure Artifact Signing issues **3-day short-lived leaf certificates**, so an RFC 3161 timestamp counter-signature (e.g., `Microsoft Public RSA Timestamping CA 2020`, OID `1.3.6.1.4.1.311.3.3.1`) is mandatory so signatures remain valid after the 3-day leaf expires.
2. **PE `.rsrc` icons:** `launcher-gui/build.rs` embeds Win32 PE `.rsrc` resources (`RT_ICON` 1–6 + `RT_GROUP_ICON` 1 = **7 resources**) so Windows Explorer displays the mod icon instead of a generic executable icon. Always inspect PE resources **after** signing to confirm signing preserved `.rsrc`.
3. **Run the automated binary verification gate (`release/verify_release_binaries.py`):**
   ```bash
   python3 /path/to/d2r-rust-toolkit/release/verify_release_binaries.py \
     --win-exe /path/to/staged/Mod-Launcher.exe \
     --verify-authenticode \
     --check-pe-icons --expected-icon-resources 7 \
     --brand-binary /path/to/staged/Mod-Launcher.exe \
     --require-brand-string "realm.example.com:6112" \
     --linux-bin /path/to/staged/linux-client/d2r-client
   ```
   Verifies:
   - `osslsigncode` (`2.16 verify`) returns exit `0` with valid digest, RFC 3161 timestamp, and certificate chain.
   - `llvm-readobj-19 --coff-resources` reports all expected icon resources (`7`) post-signing.
   - All embedded production `LAUNCHER_BRAND` strings are present (proving it is not an offline-only build).
   - Linux executables carry `+x` (`0755`), not `0644`.

## 5. Immutable Cloudflare CDN Uploads

Static release archives behind Cloudflare CDN use `max-age=3600` (1 hour) while `channels/*.json` uses `no-cache`:

- **Never overwrite a published CDN URL.** Overwriting `launcher/1.0.0/...` causes 1-hour hash mismatches for cached players. Always bump the version (`1.0.0` -> `1.0.1`) so every updated file lives at a fresh immutable path, and never delete historical paths (`deleted: 0` in `.sync/status.json`).
- **Fail-fast publishing with zero exit-code masking:** Execute upload steps under `set -euo pipefail` and write output to a log file. **Never pipe publish commands through `tail`, `head`, or `grep`**, which hides non-zero upload exit codes.
- **Upload order and live check:** Upload the full immutable site tree first (pausing concurrent large `rsync` jobs if uplink bandwidth is constrained), ensure `channels/*.json` exists before triggering `.sync/wanted`, then verify live HTTPS `200` and exact SHA-256 on every published URL before announcing the release.

## 6. GitHub Releases Asset Matrix

Create the GitHub Release **only after** CDN URLs pass live SHA-256 verification:

| Artifact | Publish Target | Notes |
| --- | --- | --- |
| Signed standalone launcher `.exe` + `.sha256` + launcher-only `.7z` (~6–21 MiB) | **GitHub Release** + CDN | Primary player download on GitHub. |
| Signed standalone server / `node-host` `.exe` + `.7z` (~18 MiB) | **GitHub Release** + CDN | Attached when shipping community node hosting. |
| Full updater archive (`<mod>-<ver>.7z`, ~310 MiB) & portable bundle (~257 MiB) | **CDN only** (link in release notes) | Do NOT upload multi-hundred-MiB game archives to GitHub Releases. |
| `*-win-staging.7z` | **Do NOT upload** | Internal staging duplicate only. |

- **GitHub `Latest` flag:** Publish active public releases with `isPrerelease: false` (`--latest`) so obsolete historical releases (such as archived D2RLoader tags) do not remain pinned as "Latest". Never delete historical releases.
- **Launcher auto-update default:** Keep launcher self-update opt-in (OFF by default) while game-data updates stay automatic, unless the owner explicitly decides otherwise.
- **Post-release closeout:** Close resolved GitHub issues with a comment naming the published version.

## 7. AGPL-3.0 §13 Corresponding Source Compliance

Because `d2r-client`, `d2r-engine`, `d2-server`, `d2-gateway`, `d2-proto`, and `d2r-mod-launcher` are licensed under **AGPL-3.0-or-later**:
- Keep all six stack forks publicly accessible with exact tags or commit SHAs matching every shipped binary and every deployed online server/gateway (AGPL §13 requires network-interacting users be offered Corresponding Source).
- Keep **only** operational secrets, PKI private keys, firewall rules, database backups, and private moderation/audit logs in private ops storage outside public repositories.
