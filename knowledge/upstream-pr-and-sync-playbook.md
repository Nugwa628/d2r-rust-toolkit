> Scope: Track B | Status: `[UPSTREAM]` + `[FORK]` + `[PR OPEN]` tagged per section | Case Study: Median XL 2012
> Baseline: 2026-12-22 | Source: Verified upstream PR, isolated sync, and git-hygiene audits (46 PRs: 4 merged, 41 open, 1 closed)

# Upstream PR & Sync Playbook

Maintaining a long-lived mod fork on top of the active **5andr0 D2R Rust stack** without drowning in merge conflicts requires strict dual-track PR discipline, API-compatibility verification against unmodified upstream consumers, isolated DAG-ordered syncs, and clean git identity from Day 1.

---

## 1. Dual-Track Authoring Rule & Hard Splits

### 1.1 Always Author Upstream-First
Any bugfix, table invariant, or performance optimization benefiting the base `5andr0` stack MUST be authored **first** on a clean standalone branch rooted directly on `upstream/main`:

```text
upstream/main  ──►  upstream-pr/<short-slug>   (clean, zero mod/fork code; PR to 5andr0)
                         │
                         └── cherry-pick ──►  <mod-branch>   (fork integration)
```

Never develop on `<mod-branch>` and try to extract an upstream PR backward — backward extraction routinely drags fork-only modules (`DataProfile`, `GameRules`, `entity_vfx`, `skill_identity`) into PR diffs.

### 1.2 Hard Split When Fork Modules Are Absent Upstream
Before opening an `upstream-pr/*` worktree, verify that every referenced module exists on `upstream/main`. When a fix wave spans both base-stack and fork-only code (e.g., Phase 3 `entity_vfx.rs`, `map_particles/generic/*`, `skill_identity::retail`):
- **Generic fixes compiling cleanly on `upstream/main`** stay on `upstream-pr/<slug>` off `upstream/main` (e.g., `d2r-engine#11` `monfx` `SpawnObjectEffect`, `d2r-engine#14` `auralencalc`).
- **Fixes depending on un-upstreamed fork modules** go onto `fix/<slug>` or `wave/<slug>` off `<mod-branch>` and remain fork-only until their prerequisite seams upstream.

### 1.3 Isolated Worktrees, Shared Target Dirs & Cross-Repo Testing
- Put PR worktrees under `/workspace/upstream-pr-wt/<repo>-<short-slug>`, sharing persistent `CARGO_TARGET_DIR` paths (`target/upstream-pr-{proto,server,engine,client,rebase}`) to prevent disk exhaustion.
- **Test cross-repo patches without dirtying `Cargo.toml` or `.cargo/config.toml`:**
  ```sh
  cargo test --offline \
    --config 'patch."https://github.com/5andr0/d2r-engine".d2r-render.path="/workspace/upstream-pr-wt/d2r-engine-my-fix/crates/d2r-render"'
  ```
- **Windows cross-compile check:** If `rust-toolchain.toml` pins a toolchain (e.g., `1.99.1`) that only has `x86_64-pc-windows-msvc` installed, run `cargo +1.99.1 check --target x86_64-pc-windows-msvc` OR override `RUSTUP_TOOLCHAIN=stable cargo-zigbuild check --offline --target x86_64-pc-windows-gnu`.

---

## 2. Standing Exceptions & "Is This Upstreamable?" Gate

### 2.1 Standing Exceptions (Do NOT Open Upstream PRs)
1. **QUIC / Realm / Multi-node / Community Hosting (Phases 1–2):** Explicitly fork-only on `<fork-org>/<mod-branch>`; never submit to `5andr0`. *(Note: the community-hosting no-expiry / `admin.sock` / PG `NO_EXPIRY_US` worktree remained in-progress / unverified pending security re-check at the 2026-12-22 baseline.)*
2. **Legacy 2D fixes prior to live in-game verification:** Hold all Legacy 2D upstream PRs until visual and in-game verification passes cleanly. *(Note: the Legacy 2D missing-weapon DCC check across 23,435 DCCs remained in-progress / unverified at the 2026-12-22 baseline, holding 11 empty `upstream-pr/legacy-*` worktrees.)*
3. **Arbitrary gameplay-altering timeout workarounds:** Never mask client load stalls with server grace timeouts (e.g., `5andr0/d2-server#2`, a 12s non-town arrival grace PR, was immediately closed and deleted). Fix the root cause instead (cross-world particle catalogue cache `d2r-engine#4`, shader RAM LRU + persistent translator pool `d2r-engine#5`, shader-pair cache `d2r-engine#10` cutting warm zone loads by 63%–72%).

### 2.2 Seven-Point "Is This Upstreamable?" Checklist
1. **Scope gate:** Outside excluded tracks (no QUIC/realm; Legacy 2D verified in-game).
2. **Base-stack benefit:** Fixes a vanilla bug, general data/protocol invariant, or frame/load perf without distorting vanilla rules.
3. **Zero fork dependencies:** Compiles on `upstream/main` without `DataProfile`, `GameRules`, or un-upstreamed Phase 3 modules.
4. **Cross-repo API compatibility:** Unmodified `5andr0/d2r-client` (including `--tests` on `d2r-bestiary-view`) compiles with zero edits.
5. **Median-free hygiene:** Zero mod names, mod codes, or private paths (`check_public.py --no-history` passes with zero `--no-verify`).
6. **Self-contained proof:** Synthetic unit tests + Windows cross-check + uncontended 1-wide muted `Xvfb` `D2R_FRAME_TRACE` proof for perf/render PRs (honestly reporting flat or regressed scenes too).
7. **Not already solved upstream:** Checked latest `upstream/main` first before opening.

---

## 3. Median-Free Synthetic Test Hygiene

- **Zero mod leakage:** Never put mod names, mod skill/item codes, private paths, or personal info in code, comments, fixtures, or commit messages. Enforce `check_public.py --no-history` via pre-commit hook (never pass `--no-verify` on PR branches).
- **Synthetic reproduction fixtures:** Reproduce mod-triggered edge cases using minimal generic synthetic TSV/fixture strings — e.g., blank `*ID` rows (`d2r-engine#9`, `d2r-client#8`), duplicate waypoint indices (`d2-proto#3`, `d2r-engine#8`), arbitrary `pSpell=3` stats (`d2-server#5`), uppercase/punctuation item codes (`d2r-engine#25`), and floorless maps (`d2r-engine#12`).
- **Trailer consistency:** Audit multi-commit PRs for uniform commit metadata and trailers before pushing.

---

## 4. Cross-Repo API Compatibility Rule (The `SharedBytes` Case)

> **Rule:** Every upstream `d2r-engine` or `d2-proto` PR MUST compile cleanly against **unmodified `5andr0/d2r-client`** — including `cargo test --no-run -p d2r-bestiary-view` — with **zero edits to `d2r-client`**.

### Worked Example (`d2r-engine` PR #19) `[PR OPEN]`
- **What broke:** To eliminate per-draw particle sidecar clones, an early commit changed `ParticleDraw.data` from `Option<ParticleFrame>` to `Option<Arc<ParticleFrame>>` and `ParticleSource::Live.frame` to `Arc<ParticleFrame>`. That immediately broke `d2r-client/crates/d2r-bestiary-view` test struct literals (`ParticleFrame { sample: [0; 308], side: BTreeMap::from([...]) }`).
- **Compatible fix pattern:**
  1. Restore the public field types (`Option<ParticleFrame>` and `frame: ParticleFrame`).
  2. Wrap only the inner map value in a zero-`unsafe` newtype `SharedBytes(Arc<[u8]>)` inside `ParticleFrame.side: BTreeMap<&'static str, SharedBytes>`, implementing `Deref<Target = [u8]>`, `AsRef<[u8]>`, `Borrow<[u8]>`, `From<Arc<[u8]> | Vec<u8> | &[u8] | Box<[u8]> | [u8; N]>`, `FromIterator<u8>`, `IntoIterator` (zero-alloc iterator), and `PartialEq` against slice/`Vec`/array types.
  3. Update mutating callers (e.g., `classfx/paladin_aura.rs`) to copy into a local `Vec<u8>` before mutating ribbon nodes so shared buffers are never mutated in place.

---

## 5. Audit-First Rebase & Partial Supersession

Whenever `5andr0` pushes a new batch of upstream commits (e.g., +54 commits across 3 repos):

1. **Read-only audit first:** Classify every open PR into **CLEAN**, **NEEDS REBASE**, **PARTIALLY SUPERSEDED**, or **FULLY SUPERSEDED** before touching any branch.
2. **Partial supersession (`d2r-client#6` example):** Upstream `45add58` fixed ownerless `0x9C` `AddQuantity` with `IN_STORE`, leaving owned `0x9D` `UpdateStats` still misclassified as shop stock. Drop the superseded `0x9C` hunk and test, retain only the `!owned_unit` `0x9D` guard, push with `--force-with-lease`, and narrow the PR title/body.
3. **GitHub CLI workaround:** `gh pr edit` can fail on GitHub's deprecated GraphQL `projectCards` field. Update PR titles and bodies reliably via REST:
   ```sh
   gh api -X PATCH repos/5andr0/<repo>/pulls/<number> \
     -f title="<narrowed title>" \
     -f body="<updated body>"
   ```
4. **Semantic conflict preservation:** On rebases touching caches or render state (e.g., `d2r-engine#10`), inspect new upstream struct fields (`soft: pair_uses_soft_depth(...)` in `ShaderPairGpu`) and EOF test blocks carefully so upstream behavior is preserved alongside the PR's optimization. Always push rebased PR branches with `--force-with-lease` and re-check `MERGEABLE` (`CLEAN`).

---

## 6. Isolated DAG-Ordered Upstream Sync

1. **Check `upstream/main` before every big wave:** Avoid duplicating fixes or optimizations `5andr0` just landed.
2. **Merge in isolated worktrees first (`sync/upstream-YYYYMMDD`):** Never merge directly in primary `<mod-branch>` checkouts. Follow the strict dependency DAG:
   ```text
   d2-proto  ──►  (d2-server, d2r-engine)  ──►  d2r-client
   ```
3. **Symbolic capability-bit discipline:** Always yield lower wire capability bits to `[UPSTREAM]`. When upstream claimed `1 << 10` for `CAP_REALM_PROOF`, fork `CAP_WIDE_STATS` shifted cleanly to `1 << 11` because zero call sites hardcoded `1024`.
4. **Legacy 2D UI duality (`d2r-ui` / `d2r-client`):** When upstream added `LegacyUiCoordinator` alongside fork Phase 5 `UiMode::Classic` (16:9 widescreen, Stat Book, Wiki, Dev Menu, 7-tab stash), adopt all upstream DC6/glyph/watchdog/render-scale gains, keep `UiMode::Classic` default, and gate `LegacyUiCoordinator` behind opt-in `D2R_LEGACY_UI_COORDINATOR=1` to avoid double-rendering and cursor projection conflicts.
5. **Pre-commit false positives on verbatim upstream files:** `check_public.py` occasionally flags verbatim upstream files containing 4-part dotted version/placeholder strings (such as `sr.rs` or `test_package_names.py`) as IPv4 literals. **Never edit verbatim upstream files or weaken `check_public.py`** — use an explicitly approved one-off `--no-verify` strictly on those upstream merge commits (or configure `check_public.py` to scan only newly introduced diff lines on merge commits).
6. **Mandatory post-sync gates before fast-forwarding `<mod-branch>`:**
   - Full offline unit tests (`d2-server` `mod_system` requires `--test-threads=1`; `d2r-client` requires `--features world --lib` because default-feature `serde` gating fails `cargo check` without `--features world`).
   - Windows cross-compile check + independent read-only review of every conflict-resolution commit.
   - 1-wide uncontended muted `Xvfb` live CPU/FPS benchmark confirming zero visual or frame-time regressions.
   - Immediately prune temporary `sync/upstream-*` worktrees and sync target dirs to reclaim disk space.

---

## 7. Non-Destructive Commit-Email Rewrite Protocol

Leaving repo-local `user.email` unset causes commits to inherit a personal global email across sibling repos (315 commits across 5 repos in the Median XL 2012 port).

### 7.1 Prevention (Mandatory at Bootstrap)
Set repo-local noreply identity on **every** cloned repo immediately:
```sh
git config user.name "<fork-handle>"
git config user.email "<fork-noreply>"
```

### 7.2 Safe Rewrite Protocol (If Personal Emails Already Landed)
1. **Create local backups first:** `git branch` or `git update-ref refs/backup/pre-email-rewrite-YYYYMMDD/<branch> HEAD` on every affected repo.
2. **Rewrite ONLY `upstream/main..<mod-branch>`:** Never rewrite commits reachable from `upstream/main`. If an upstream commit was cherry-picked onto `<mod-branch>`, preserve the original upstream `author` and rewrite `committer` only.
3. **Prove tree identity:** Assert `git diff refs/backup/pre-email-rewrite-YYYYMMDD/<branch> HEAD` is completely empty on every rewritten repo.
4. **NEVER run `git push --all` or `git push --mirror`:** Backup refs (`refs/backup/*`) and old topic branches (`feat/*`) still point to pre-rewrite personal-email commits and would leak them to the remote. Push explicit refspecs only:
   ```sh
   git push origin <mod-branch>:refs/heads/<mod-branch>
   ```
5. **Timing rule:** Complete all email rewrites **before** stamping commit SHAs into `release-manifest.json` or updating `Cargo.lock` git pins.
