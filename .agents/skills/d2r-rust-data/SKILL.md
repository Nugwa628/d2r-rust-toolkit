---
name: d2r-rust-data
description: Author and validate D2R Rust mod tables, strings, overlays, loot filters, and mod.toml manifests offline. Use for Tier 1 data edits and schema checks.
---

# Author and validate mod data

1. **TSV format:** edit `data/global/excel/*.txt` in Latin-1 with CRLF line endings; treat indexed tables as append-only (`Expansion` rows are skipped separators, while blank keys still consume numeric row IDs).
2. **Offline inspection and checks:** query rows with `python3 -m rustkit tsv show|find`, validate tables with `python3 -m rustkit validate --profile <profile>`, and verify manifests with `python3 -m rustkit check-manifest <mod.toml>`.
3. **Profiles vs rules (`[FORK]`):** separate `DataProfile` (table schemas and ID ceilings) from `GameRules` (gameplay behavior); verify every `mod.toml` field against [mod-toml-reference.md](../../../knowledge/mod-toml-reference.md) rather than outdated client docs.
4. **Asset overlays (`[FORK]`):** wire loose HD/Legacy overrides via `[[asset_overlays]]` following VFS precedence in [data-profiles-vfs-and-limits.md](../../../knowledge/data-profiles-vfs-and-limits.md); the Rust stack uses no `.bin` table cache.
5. **Strings and loot filters:** separate vanilla `d2r:` string keys from `<ns>:` mod namespaces, and keep `[[loot_filters]]` entries inside engine rule caps before testing in-client.
