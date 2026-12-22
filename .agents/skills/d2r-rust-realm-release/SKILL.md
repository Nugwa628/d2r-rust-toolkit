---
name: d2r-rust-realm-release
description: Operate QUIC/PG16 multi-node realms and package, sign, and publish d2r-mod-launcher releases. Use for realm administration, binary verification, signing, or CDN rollout.
---

# Operate realms and ship releases

1. **Multi-node realm ops (`[FORK]`):** run rootless PostgreSQL 16 + QUIC `d2-node/1`, rotate ticket keys with `key stage` then `key activate`, and let `--mods-dir` auto-derive the canonical manifest digest ([realm-multinode-ops.md](../../../knowledge/realm-multinode-ops.md); note: community no-expiry `admin.sock` worktree is in-progress/unverified).
2. **Launcher brand trap (`[FORK]`):** confirm `LAUNCHER_BRAND` targets the intended prod vs offline profile before compiling `d2r-mod-launcher` ([launcher-build-release.md](../../../knowledge/launcher-build-release.md)).
3. **Verify before signing:** run `python3 release/verify_release_binaries.py` across all built binaries and manifests ([release-and-hosting.md](../../../docs/release-and-hosting.md)) to catch brand, version, or hash mismatches early.
4. **Windows PE signing:** sign Windows artifacts with Azure Artifact Signing + `osslsigncode 2.16` and re-check post-sign PE `.rsrc` integrity before upload.
5. **Immutable rollout and approval:** obtain explicit owner approval first, upload GitHub Latest assets and immutable Cloudflare CDN objects, flip `channels/*.json` last, and keep AGPL-3.0 §13 source offers published.
