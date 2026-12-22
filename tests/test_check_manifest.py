"""Unit tests for rustkit.check_manifest (ModManifest validation, traps, UPSTREAM vs FORK)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rustkit import check_manifest
from rustkit.__main__ import main


class CheckManifestTests(unittest.TestCase):
    def check_toml(self, text: str, mod_dir: Path | None = None) -> check_manifest.ManifestReport:
        data = check_manifest.parse_toml(text)
        return check_manifest.check_manifest_dict(data, mod_dir=mod_dir)

    def test_valid_upstream_manifest(self) -> None:
        rep = self.check_toml(
            """
            id = "axe-boost"
            name = "Axe Boost"
            version = "1.0.0"
            min_version = "1.0.0"
            side = "both"

            [[data_patches.tables]]
            table = "weapons"
            key_column = "code"
            row_key = "hax"
            column = "maxdam"
            op = "set"
            value = "77"
            """
        )
        self.assertTrue(rep.ok, rep.errors)
        self.assertEqual(rep.warnings, [])
        self.assertEqual(rep.target_stack, "UPSTREAM")
        self.assertEqual(rep.fork_features, [])
        self.assertIn("data_patches.tables", rep.upstream_features)
        # Server-relevant manifest includes mods-state.json client-only note
        self.assertTrue(any("mods-state.json" in n for n in rep.notes), rep.notes)

    def test_valid_fork_overlay_and_wasm_manifests(self) -> None:
        overlay = self.check_toml(
            """
            id = "median-xl-2012"
            name = "Median XL 2012"
            version = "0.1.0"
            data_profile = "d2r34-extended"
            game_rules = "classic-113c"
            license = "MIT"
            authors = ["Median XL 2012 contributors"]

            [[asset_overlays]]
            dir = "data"
            virtual_prefix = "data"
            priority = 0

            [[reference_panels]]
            id = "wiki"
            title = "Wiki"
            file = "data/wiki/wiki.tsv"
            key = "J"
            """
        )
        self.assertTrue(overlay.ok, overlay.errors)
        self.assertEqual(overlay.warnings, [])
        self.assertEqual(overlay.target_stack, "FORK")
        for feat in ("asset_overlays", "authors", "data_profile", "game_rules", "license", "reference_panels"):
            self.assertIn(feat, overlay.fork_features)

        wasm_mod = self.check_toml(
            """
            id = "example-hud"
            name = "Example HUD"
            version = "1.2.3-rc.1"
            side = "client"
            client_only = true
            wasm_client_module = "example_hud.wasm"
            capabilities = ["hud", "world_read"]

            [[keybinds]]
            id = "toggle-hud"
            label = "Toggle HUD"
            default = "F9"
            secondary_default = "Ctrl+F9"
            """
        )
        self.assertTrue(wasm_mod.ok, wasm_mod.errors)
        self.assertEqual(wasm_mod.warnings, [])
        self.assertEqual(wasm_mod.target_stack, "FORK")
        # Client-only mod does NOT emit mods-state.json server caveat
        self.assertFalse(any("mods-state.json" in n for n in wasm_mod.notes))

    def test_invalid_fields_rejected(self) -> None:
        rep = self.check_toml(
            """
            id = "bad id!"
            name = ""
            version = "1.0"
            min_version = "not-semver"
            side = "invalid"
            data_profile = "d2r-99"
            game_rules = "homebrew"
            capabilities = ["hud", "root_access"]
            dependencies = ["dep-a"]
            conflicts = ["dep-a"]

            [[asset_overlays]]
            dir = "../escape"

            [[asset_overlays]]
            dir = "/absolute"

            [[asset_overlays]]
            dir = "bad\\\\slash"

            [[asset_overlays]]
            dir = "C:drive"

            [[keybinds]]
            id = "k1"
            label = "Empty Bind"
            default = "   "
            secondary_default = ""
            """
        )
        self.assertFalse(rep.ok)
        joined = "\n".join(rep.errors)
        for expected in (
            "invalid 'id'",
            "missing required non-empty string field 'name'",
            "invalid SemVer 'version'",
            "invalid SemVer 'min_version'",
            "invalid 'side'",
            "invalid 'data_profile'",
            "invalid 'game_rules'",
            "invalid capability 'root_access'",
            "both 'dependencies' and 'conflicts'",
            "must not contain '.' or '..'",
            "no leading '/'",
            r"no '\'",
            "must not contain ':'",
            "keybinds[0].default",
            "keybinds[0].secondary_default",
        ):
            self.assertIn(expected, joined)

    def test_unknown_keys_and_deprecated_author_warnings(self) -> None:
        rep = self.check_toml(
            """
            id = "legacy-meta"
            name = "Legacy Meta"
            version = "1.0.0"
            author = "Someone"
            mystery_flag = true
            """
        )
        self.assertTrue(rep.ok, rep.errors)
        self.assertTrue(any("top-level 'author'" in w and "authors = [...]" in w for w in rep.warnings), rep.warnings)
        self.assertTrue(any("unknown top-level key 'mystery_flag'" in w for w in rep.warnings), rep.warnings)

    def test_server_builtin_double_opt_in_and_stash_tabs_layout_traps(self) -> None:
        # Missing [config.vendor-refresh] enabled = true warns
        rep_missing = self.check_toml(
            """
            id = "example-vendor"
            name = "Vendor Refresh"
            version = "1.0.0"
            builtin_plugin = "vendor-refresh"
            """
        )
        self.assertTrue(rep_missing.ok)
        self.assertEqual(rep_missing.target_stack, "FORK")
        self.assertTrue(any("double opt-in" in w for w in rep_missing.warnings), rep_missing.warnings)

        # Present [config.vendor-refresh] enabled = true passes cleanly
        rep_ok = self.check_toml(
            """
            id = "example-vendor"
            name = "Vendor Refresh"
            version = "1.0.0"
            builtin_plugin = "vendor-refresh"

            [config.vendor-refresh]
            enabled = true
            gold_cost = 0
            """
        )
        self.assertTrue(rep_ok.ok)
        self.assertEqual(rep_ok.warnings, [])

        # stash-tabs enabled alongside bankexpansionlayouthd.json warns explicitly
        with tempfile.TemporaryDirectory() as tmp:
            mod_dir = Path(tmp)
            layout = mod_dir / "data" / "global" / "ui" / "layouts" / "bankexpansionlayouthd.json"
            layout.parent.mkdir(parents=True)
            layout.write_text("{}", encoding="utf-8")
            rep_stash = self.check_toml(
                """
                id = "example-stash"
                name = "Stash Tabs"
                version = "1.0.0"
                builtin_plugin = "stash-tabs"

                [[asset_overlays]]
                dir = "data"

                [config.stash-tabs]
                enabled = true
                """,
                mod_dir=mod_dir,
            )
            self.assertTrue(rep_stash.ok)
            self.assertTrue(
                any("bankexpansionlayouthd.json" in w and "duplicates" in w for w in rep_stash.warnings),
                rep_stash.warnings,
            )

    def test_cli_check_manifest_json_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod_dir = Path(tmp)
            (mod_dir / "mod.toml").write_text(
                'id = "cli-mod"\nname = "CLI Mod"\nversion = "1.0.0"\nauthor = "Old Style"\n',
                encoding="utf-8",
            )

            def cli(*args: str) -> tuple[int, str, str]:
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["check-manifest", *args])
                return code, out.getvalue(), err.getvalue()

            # Accepts mod directory directly
            code, out, err = cli(str(mod_dir), "--format", "json")
            self.assertEqual(code, 0, err)
            payload = json.loads(out)
            self.assertEqual(payload["mod_id"], "cli-mod")
            self.assertEqual(payload["target_stack"], "UPSTREAM")
            self.assertEqual(len(payload["warnings"]), 1)

            # --strict turns warnings into exit 1
            code_strict, _, _ = cli(str(mod_dir / "mod.toml"), "--strict")
            self.assertEqual(code_strict, 1)

            # Missing file -> exit 2
            code_missing, _, _ = cli(str(mod_dir / "missing.toml"))
            self.assertEqual(code_missing, 2)


if __name__ == "__main__":
    unittest.main()
