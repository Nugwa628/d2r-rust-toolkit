# Downstream Setup (Track A Mod or Track B Port)

Step-by-step guide for wiring a Track A Rust-stack mod repository or a Track B D2RLoader port repository to `d2r-rust-toolkit`. Keep machine-specific paths, credentials, and game directories out of tracked files.

## 1. Place the Toolkit and Pin It

Clone `d2r-rust-toolkit` beside your project repository (or export `D2R_RUST_TOOLKIT=/path/to/d2r-rust-toolkit`):

```bash
git clone https://github.com/Nugwa628/d2r-rust-toolkit.git /path/to/repos/d2r-rust-toolkit
git -C /path/to/repos/d2r-rust-toolkit rev-parse HEAD > /path/to/repos/my-mod/toolkit.version
```

Copy `templates/toolkit_boot.py` into your repo's `scripts/` folder if local Python scripts need to locate `rustkit` or `tools/` from worktrees (see [toolkit-finder.md](toolkit-finder.md)).

## 2. Configure `.d2r-project.toml` and Consumer `AGENTS.md`

1. Copy [`templates/d2r-project.example.toml`](../templates/d2r-project.example.toml) to `.d2r-project.toml` in your repo root and fill in `[project].repo` (`owner/name`), `default_branch`, `[branches].ticket`, and gate/test settings.
2. Copy [`templates/agents/AGENTS.md`](../templates/agents/AGENTS.md) to `AGENTS.md` in your repo root so AI agents route through `.agents/skills/d2r-rust-toolkit/SKILL.md` without duplicating toolkit prose.
3. For Track B ports, also copy `templates/port-inventory.md` -> `docs/PORT_INVENTORY.md`, `templates/deviations.md` -> `docs/DEVIATIONS.md`, and `templates/GLOSSARY.md` -> `GLOSSARY.md`, and initialize `changelog.d/` from `templates/changelog.d/README.md`.
4. Configure repo-local GitHub noreply identity immediately so personal emails never enter commit history:
   ```bash
   git -C /path/to/repos/my-mod config user.name "<github-handle>"
   git -C /path/to/repos/my-mod config user.email "<id>+<github-handle>@users.noreply.github.com"
   ```

## 3. Install Privacy Hooks and Private-Terms List

Create an external private-words list outside every repository (one banned substring per line, `#` comments allowed):

```bash
mkdir -p ~/.d2r-modkit
# Add any internal project names, personal names, hosts, or domains to ~/.d2r-modkit/private_terms.txt
```

Install `pre-commit`, `commit-msg`, and `pre-push` hooks from your **toolkit clone** (never from a temporary plugin cache, because the installed hooks store the scanner path):

```bash
python3 /path/to/repos/d2r-rust-toolkit/tools/install_hooks.py --root /path/to/repos/my-mod
```

Every hook runs `tools/check_public.py` (which reads `~/.d2r-modkit/private_terms.txt`, or `D2R_RUST_PRIVATE_TERMS` / `D2RAI_PRIVATE_TERMS`) and masks private-term hits as `private term #N`.

## 4. Register Local `.claude-plugin` Skills

Register the toolkit checkout in `~/.claude/settings.json` (or via `claude plugin marketplace add /path/to/repos/d2r-rust-toolkit && claude plugin install d2r-rust-toolkit@d2r-rust-local`) so all 14 skills and the `SessionStart` stale-branch hook (`hooks/stale_branch.sh`) activate automatically in your downstream repo (see [ai-workflow.md](ai-workflow.md#8-using-toolkit-skills-from-another-repo-local-plugin)). Codex and Antigravity agents read `.agents/skills/` directly from the toolkit checkout.

## 5. Verify Local Capabilities with `tools/doctor.py`

Run the read-only doctor for the capabilities your role needs:

```bash
# Data & docs contributor
python3 /path/to/repos/d2r-rust-toolkit/tools/doctor.py --project /path/to/repos/my-mod --capability docs --capability data

# Full Track A Rust + muted Linux Vulkan Xvfb + realm developer
python3 /path/to/repos/d2r-rust-toolkit/tools/doctor.py \
  --project /path/to/repos/my-mod \
  --capability rust --capability cross-win --capability game --capability xvfb --capability realm

# Track B port contributor (with D2R_PORT_SOURCE=/path/to/source-d2rloader-mod)
python3 /path/to/repos/d2r-rust-toolkit/tools/doctor.py \
  --project /path/to/repos/my-mod \
  --capability data --capability rust --capability game --capability port
```

Keep local paths (`D2R_GAME`, writable `D2R_GAME_FILES`, `D2R_TRANSLATOR`, `D2R_PORT_SOURCE`, `CARGO_TARGET_DIR`) in an untracked `.env` or ignored local config copied from a tracked placeholder example. Never point `D2R_GAME_FILES` at read-only `D2R_GAME`.

## 6. Wire Hosted CI (`hosted-mod.yml`) and Clean-Checkout Validation

Public CI runners run only clean-checkout tests and privacy/portability scans (zero game files, zero secrets, never self-hosted runners on untrusted fork PRs).

1. Wire your workflow to the reusable workflow in `.github/workflows/hosted-mod.yml` (modeled in [`examples/hosted-mod/`](../examples/hosted-mod/)), pinning the toolkit ref to a full 40-character commit SHA.
2. Verify in a fresh clone or clean worktree with no machine-local files:
   ```bash
   python3 -m unittest discover tests
   python3 -m rustkit check-manifest mods/<my-mod>/mod.toml
   python3 -m rustkit validate --data mods/<my-mod>
   python3 /path/to/repos/d2r-rust-toolkit/tools/check_public.py --root . --portability --no-history
   ```
3. `--portability` additionally flags hardcoded drive paths (`C:\...`, `D:/...`) in code and config files (`.py`, `.sh`, `.ps1`, `.toml`, `.json`, `.yml`, `.cpp`, `.h`); legitimate fixture lines can carry an inline `portability: ok (<reason>)` comment or a narrow entry in `check_public.allow`. Private-term hits can never be allow-listed.

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Tests pass locally but fail in a fresh clone | Untracked file or fixed path leaked in; run `check_public.py --portability --no-history` and inspect every hit. |
| `ToolkitNotFound` inside a git worktree | Check `D2R_RUST_TOOLKIT` or place `d2r-rust-toolkit` as a sibling of the main repo parent ([toolkit-finder.md](toolkit-finder.md)). |
| `doctor.py` stops on pin mismatch | Create the detached pinned worktree and export `D2R_RUST_TOOLKIT` using the exact two commands printed by `doctor.py`. |
| `check_public.py` reports "no private terms file" | Create `~/.d2r-modkit/private_terms.txt` or set `D2R_RUST_PRIVATE_TERMS`; generic PII/secret checks still ran. |
| Side-by-side Track B port collides with `d2rAI-toolkit` | Keep `d2rAI-toolkit` (`modkit`) and `d2r-rust-toolkit` (`rustkit`) as separate siblings; package names and env vars (`D2R_TOOLKIT` vs `D2R_RUST_TOOLKIT`) are disjoint. |
