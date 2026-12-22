---
name: d2r-rust-port-assets-ui
description: Port HD/Legacy 2D assets, SpA1 sprites, audio, and UI layouts to the Rust stack using offline censuses and 1:1 visual checks. Use for Track B asset and UI work.
---

# Port assets, audio, and UI

1. **Offline censuses first:** run `mod_m3d_kinds`, `mod_particles_census`, `particle-pack-census`, and `mod_sound_census`, and verify the `skill_identity::retail` gate before changing renderers ([hd-legacy-rendering-audio.md](../../../knowledge/hd-legacy-rendering-audio.md)).
2. **Sprites and audio rules:** inspect or pack v31 `.sprite` and `.lowend.sprite` files with `python3 tools/spa1.py`, and keep `d2r-audio` FLAC/OGG asset paths strictly lowercase.
3. **1:1 UI parity before code:** compare original `*hd.json` layouts and reference screenshots before writing Rust UI overrides ([porting-d2rloader-mods.md](../../../knowledge/porting-d2rloader-mods.md)).
4. **Legacy 2D hot-swap:** check `G` hot-swap and 16:9 framing under muted Xvfb ([d2r-rust-testing](../d2r-rust-testing/SKILL.md)); note that the legacy attack-animation missing-weapon check remains in-progress/unverified.
5. **External asset tooling boundary:** invoke `d2rAI-toolkit/assetkit` externally for offline 3D/particle asset pipelines—never copy its BSD-3-AI code into MIT repositories.
