# changelog.d: one small file per change

A pull request that changes something players notice adds a fragment file in `changelog.d/` instead of editing
`CHANGELOG.md`, preventing merge conflicts across parallel lanes. `release/changelog.py` folds every `*.md` fragment
into `CHANGELOG.md` and deletes the fragments only after writing the updated changelog.

Copy this convention into your mod repo rather than copying this README verbatim (any `README.md` inside
`changelog.d/` is ignored by `release/changelog.py`, and a `.gitkeep` keeps the folder tracked when empty).

## Fragment format

Name fragments `<issue>-<short-slug>.md` (e.g. `42-belt-keybinds.md`); fragments fold in sorted filename order.
Write player-facing bullets, optionally headed by one `#### <Category>` line:

```markdown
#### Controls

- Added customizable belt slot keybinds (`1`–`4`) and fixed Quick Cast skill flyout binding (#42).
```

- Bullets under an existing `#### <Category>` append to that category; a new category appends at the end.
- Bullets with no `####` header append to the end of the section outside any category.
- Start each bullet with a verb in player language (no internal file paths, crate names, or lane IDs) and end with
  `(#<issue>)`. Start required player actions in bold (`**Restart the launcher.**`).
- Include only bullets (and at most one `####` heading) — no version or date line.

## Folding into `CHANGELOG.md`

Keep a `### Unreleased` section at the top of `CHANGELOG.md`. Before cutting a release, rename `### Unreleased` to
`### <version> (<YYYY-MM-DD>)` (three `#` marks) and run:

```bash
python3 <toolkit>/release/changelog.py fold --root . --version beta-1.0.2
```

(Pass `--changelog` / `--fragments` to override defaults, or configure `[repos]` in `release.toml`.)

## Starter `CHANGELOG.md`

```markdown
# Changelog

All player-facing changes, newest first.

### Unreleased
```

Example folded release section:

```markdown
### beta-1.0.2 (2026-12-21)

**Update the launcher to 1.1.0 for Host Game Node support.**

#### Fixes

- Fixed screen tearing on Linux X11 when VSync is enabled (#58).

#### New

- Added realm-wide Global Chat (`/g <message>`, `/global on|off`) (#61).
```
