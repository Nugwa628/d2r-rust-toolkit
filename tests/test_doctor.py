"""Tests for tools/doctor.py (run: python3 -m unittest tests/test_doctor.py)."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "user.name",
    "GIT_CONFIG_VALUE_0": "t",
    "GIT_CONFIG_KEY_1": "user.email",
    "GIT_CONFIG_VALUE_1": "t@users.noreply.github.com",
}


def make_exe(directory: Path, name: str, script: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / name
    p.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return p


def make_toolkit(tk: Path) -> None:
    (tk / "rustkit").mkdir(parents=True, exist_ok=True)
    skill = tk / ".agents" / "skills" / "d2r-rust-toolkit" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text("---\nname: d2r-rust-toolkit\ndescription: router\n---\nbody\n", encoding="utf-8")
    (tk / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "tools" / "toolkit_path.py", tk / "tools" / "toolkit_path.py")
    shutil.copy(ROOT / "tools" / "doctor.py", tk / "tools" / "doctor.py")


@unittest.skipUnless(shutil.which("git") and shutil.which("sh"), "needs git and sh")
class DoctorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.tk = self.tmp / "repos" / "d2r-rust-toolkit"
        make_toolkit(self.tk)
        self.mod = self.tmp / "repos" / "mod"
        self.mod.mkdir(parents=True)
        self.bin = self.tmp / "fake-bin"
        self.bin.mkdir()
        # Symlink real git & sh so PATH can be isolated to fake-bin cleanly.
        for tool in ("git", "sh"):
            real = shutil.which(tool)
            if real:
                (self.bin / tool).symlink_to(real)
        keep = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("D2R_", "D2_", "PG16_", "POSTGRESQL_", "GIT_"))
        }
        self.base_env = {**keep, **GIT_ENV, "PATH": str(self.bin)}

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
            env=self.base_env,
        ).stdout.strip()

    def run_doctor(self, *args: str, env: dict[str, str] | None = None, project: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.tk / "tools" / "doctor.py"), "--project", str(project or self.mod), *args],
            capture_output=True,
            text=True,
            env=self.base_env if env is None else env,
            cwd=self.tmp,
        )

    def test_docs_and_data_default_succeed_and_mark_others_optional(self):
        res = self.run_doctor("--capability", "docs", "--capability", "data")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("OK: Python", res.stdout)
        self.assertIn("OK: git", res.stdout)
        self.assertIn(f"OK: toolkit {self.tk}", res.stdout)
        self.assertIn("OPTIONAL: toolkit.version pin", res.stdout)
        self.assertIn("OK: Python stdlib data modules", res.stdout)
        self.assertIn("OPTIONAL: rustc", res.stdout)
        self.assertIn("OPTIONAL: Xvfb", res.stdout)
        self.assertNotIn("MISSING:", res.stdout)

    def test_json_output_structure(self):
        res = self.run_doctor("--capability", "docs", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(Path(data["toolkit"]).resolve(), self.tk.resolve())
        self.assertEqual(data["requested_capabilities"], ["docs"])
        statuses = {c["status"] for c in data["checks"]}
        self.assertIn("OK", statuses)
        self.assertIn("OPTIONAL", statuses)
        self.assertNotIn("MISSING", statuses)

    def test_missing_toolkit_fails_cleanly(self):
        lonely = self.tmp / "lonely"
        lonely.mkdir()
        res = self.run_doctor("--capability", "docs", "--json", project=lonely)
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertIsNone(data["toolkit"])
        self.assertTrue(any(c["status"] == "MISSING" and c["thing"] == "toolkit" for c in data["checks"]))

    def test_pin_mismatch_is_read_only_and_prints_worktree_recipe(self):
        self.git(self.tk, "init", "-q")
        self.git(self.tk, "add", ".")
        self.git(self.tk, "commit", "-q", "-m", "pinned")
        pin = self.git(self.tk, "rev-parse", "HEAD")
        (self.tk / "later.txt").write_text("later\n", encoding="utf-8")
        self.git(self.tk, "add", "later.txt")
        self.git(self.tk, "commit", "-q", "-m", "later")
        head = self.git(self.tk, "rev-parse", "HEAD")

        self.git(self.mod, "init", "-q")
        (self.mod / "toolkit.version").write_text(pin + "\n", encoding="utf-8")

        res = self.run_doctor("--capability", "docs")
        self.assertEqual(res.returncode, 1)
        self.assertIn(f"MISSING: toolkit pin {pin}", res.stdout)
        wt = Path(f"{self.tk}-{pin[:12]}")
        self.assertIn(f'git -C "{self.tk}" worktree add --detach "{wt}" {pin}', res.stdout)
        self.assertIn(f'export D2R_RUST_TOOLKIT="{wt}"', res.stdout)
        # Strictly read-only: HEAD did not move.
        self.assertEqual(self.git(self.tk, "rev-parse", "HEAD"), head)

    def test_rust_capability_and_wasm_target(self):
        make_exe(self.bin, "rustc", 'echo "rustc 1.85.0"')
        make_exe(self.bin, "cargo", 'echo "cargo 1.85.0"')
        make_exe(self.bin, "rustup", 'echo "x86_64-unknown-linux-gnu"')

        res = self.run_doctor("--capability", "rust")
        self.assertEqual(res.returncode, 1)
        self.assertIn("OK: rustc (rustc 1.85.0)", res.stdout)
        self.assertIn("OK: cargo", res.stdout)
        self.assertIn("OK: rustup", res.stdout)
        self.assertIn("MISSING: rustup target wasm32-unknown-unknown", res.stdout)

        make_exe(self.bin, "rustup", 'printf "x86_64-unknown-linux-gnu\\nwasm32-unknown-unknown\\n"')
        res2 = self.run_doctor("--capability", "rust")
        self.assertEqual(res2.returncode, 0, res2.stdout)
        self.assertIn("OK: rustup target wasm32-unknown-unknown", res2.stdout)

    def test_cross_win_capability(self):
        make_exe(self.bin, "clang", "echo clang")
        make_exe(self.bin, "lld-link", "echo lld-link")
        res = self.run_doctor("--capability", "cross-win")
        self.assertEqual(res.returncode, 1)
        self.assertIn("MISSING: Windows cross-build driver", res.stdout)

        make_exe(self.bin, "cargo-zigbuild", "echo zigbuild")
        res2 = self.run_doctor("--capability", "cross-win")
        self.assertEqual(res2.returncode, 0, res2.stdout)
        self.assertIn("OK: Windows cross-build driver (cargo-zigbuild)", res2.stdout)

    def test_game_capability_and_same_dir_guard(self):
        game = self.tmp / "d2r-retail"
        game.mkdir()
        (game / ".build.info").write_text("Branch!STRING:0\n", encoding="utf-8")
        cache = self.tmp / "d2r-cache"
        cache.mkdir()
        translator = make_exe(self.tmp / "tools-bin", "dxbc-shader-translator", "exit 0")

        # Misconfigured: D2R_GAME_FILES pointing at D2R_GAME must fail.
        bad_env = {
            **self.base_env,
            "D2R_GAME": str(game),
            "D2R_GAME_FILES": str(game),
            "D2R_TRANSLATOR": str(translator),
        }
        res_bad = self.run_doctor("--capability", "game", env=bad_env)
        self.assertEqual(res_bad.returncode, 1)
        self.assertIn("MISSING: D2R_GAME_FILES writable cache", res_bad.stdout)
        self.assertIn("NOT the read-only D2R_GAME install", res_bad.stdout)

        # Properly separated writable cache succeeds.
        good_env = {**bad_env, "D2R_GAME_FILES": str(cache)}
        res_ok = self.run_doctor("--capability", "game", env=good_env)
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout)
        self.assertIn("OK: D2R_GAME read-only CASC", res_ok.stdout)
        self.assertIn("OK: D2R_GAME_FILES writable cache", res_ok.stdout)
        self.assertIn("OK: dxbc-shader-translator", res_ok.stdout)

    def test_xvfb_capability(self):
        for exe in ("Xvfb", "xdotool", "import"):
            make_exe(self.bin, exe, "exit 0")
        res = self.run_doctor("--capability", "xvfb")
        self.assertEqual(res.returncode, 1)
        self.assertIn("MISSING: pactl", res.stdout)

        make_exe(self.bin, "pactl", "exit 0")
        res2 = self.run_doctor("--capability", "xvfb")
        self.assertEqual(res2.returncode, 0, res2.stdout)

    def test_realm_capability(self):
        pg = self.tmp / "pg16"
        make_exe(pg, "initdb", 'echo "initdb (PostgreSQL) 16.4"')
        make_exe(pg, "pg_ctl", 'echo "pg_ctl (PostgreSQL) 16.4"')
        gw = make_exe(self.tmp / "realm-bin", "d2-gateway", "exit 0")
        srv = make_exe(self.tmp / "realm-bin", "d2-server", "exit 0")

        env = {
            **self.base_env,
            "PG16_BIN": str(pg),
            "D2_GATEWAY_BIN": str(gw),
            "D2_SERVER_BIN": str(srv),
        }
        res = self.run_doctor("--capability", "realm", env=env)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("OK: PostgreSQL 16 initdb", res.stdout)
        self.assertIn("OK: PostgreSQL 16 pg_ctl", res.stdout)
        self.assertIn("OK: d2-gateway", res.stdout)
        self.assertIn("OK: d2-server", res.stdout)

    def test_port_capability_optional_ok_and_missing(self):
        # Unset is OPTIONAL and passes.
        res_opt = self.run_doctor("--capability", "port")
        self.assertEqual(res_opt.returncode, 0, res_opt.stdout)
        self.assertIn("OPTIONAL: D2RLoader source mod dir", res_opt.stdout)

        # Valid directory is OK.
        src = self.tmp / "source-mod"
        src.mkdir()
        res_ok = self.run_doctor("--capability", "port", env={**self.base_env, "D2R_PORT_SOURCE": str(src)})
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout)
        self.assertIn(f"OK: D2RLoader source mod dir ({src})", res_ok.stdout)

        # Explicitly set nonexistent directory is MISSING.
        missing = self.tmp / "no-such-mod"
        res_bad = self.run_doctor("--capability", "port", env={**self.base_env, "D2R_PORT_SOURCE": str(missing)})
        self.assertEqual(res_bad.returncode, 1)
        self.assertIn("MISSING: D2RLoader source mod dir", res_bad.stdout)


if __name__ == "__main__":
    unittest.main()
