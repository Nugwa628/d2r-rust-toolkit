"""Tests for tools/run_xvfb_client.py (run: python3 -m unittest tests/test_run_xvfb_client.py)."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import run_xvfb_client as runner  # noqa: E402


DETAILED_PACTL_NON_GAME = """Sink Input #10
\tDriver: protocol-native.c
\tProperties:
\t\tmedia.name = "YouTube - Mozilla Firefox"
\t\tapplication.name = "Firefox"
\t\tapplication.process.binary = "firefox"

Sink Input #11
\tDriver: protocol-native.c
\tProperties:
\t\tmedia.name = "Spotify"
\t\tapplication.name = "Spotify"
\t\tapplication.process.binary = "spotify"

Sink Input #12
\tDriver: protocol-native.c
\tProperties:
\t\tmedia.name = "audio stream"
\t\tapplication.name = "mpv Media Player"
\t\tapplication.process.binary = "mpv"

Sink Input #13
\tDriver: protocol-native.c
\tProperties:
\t\tmedia.name = "Discord Voice"
\t\tapplication.name = "Chromium"
\t\tapplication.process.binary = "chrome"
"""

DETAILED_PACTL_WITH_GAME = (
    DETAILED_PACTL_NON_GAME
    + """
Sink Input #42
\tDriver: protocol-native.c
\tProperties:
\t\tmedia.name = "AudioStream"
\t\tapplication.name = "d2r-client"
\t\tapplication.process.binary = "d2r-client"
"""
)


class _FakeProc:
    def __init__(self, label: str, log: list[str], *, alive: bool = True):
        self.label = label
        self.log = log
        self._alive = alive

    def poll(self):
        return None if self._alive else 0

    def terminate(self):
        self.log.append(f"terminate:{self.label}")
        self._alive = False

    def wait(self, timeout=None):
        self.log.append(f"wait:{self.label}")
        return 0

    def kill(self):
        self.log.append(f"kill:{self.label}")
        self._alive = False


class RunXvfbClientTests(unittest.TestCase):
    def test_build_muted_env_enforces_mute_isolation_and_unsets_wayland(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / "retail-ro"
            cache = root / "cache-rw"
            run = root / "run"
            game.mkdir()
            cache.mkdir()

            base = {
                "PATH": "/usr/bin:/bin",
                "WAYLAND_DISPLAY": "wayland-0",
                "XDG_SESSION_TYPE": "wayland",
                "D2R_AUDIO": "1",
                "D2R_AUDIO_OFFLINE": "0",
            }
            # Even if extra_env tries to unmute or inject Wayland, mandatory invariants win.
            env = runner.build_muted_env(
                run_dir=run,
                game_dir=game,
                cache_dir=cache,
                display=":96",
                extra_env={"D2R_AUDIO": "1", "D2R_MUSIC": "1", "WAYLAND_DISPLAY": "wayland-1", "D2R_FRAME_TRACE": "f.csv"},
                base_env=base,
            )

            self.assertNotIn("WAYLAND_DISPLAY", env)
            self.assertNotIn("XDG_SESSION_TYPE", env)
            self.assertEqual(env["DISPLAY"], ":96")
            self.assertEqual(env["D2R_AUDIO"], "0")
            self.assertEqual(env["D2R_MUSIC"], "0")
            self.assertEqual(env["D2R_AUDIO_3D"], "0")
            self.assertEqual(env["D2R_AUDIO_STEAM"], "0")
            self.assertEqual(env["D2R_LOGO_VIDEO"], "0")
            self.assertEqual(env["D2R_AUDIO_OFFLINE"], "44100")
            self.assertEqual(env["MESA_VK_WSI_DEBUG"], "sw")
            self.assertEqual(env["RUST_MIN_STACK"], "33554432")
            self.assertEqual(env["D2R_GAME"], str(game.resolve()))
            self.assertEqual(env["D2R_GAME_FILES"], str(cache.resolve()))
            self.assertEqual(env["D2R_SETTINGS_DIR"], str((run / "settings").resolve()))
            self.assertEqual(env["HOME"], str((run / "home").resolve()))
            self.assertEqual(env["XDG_CONFIG_HOME"], str((run / "home" / ".config").resolve()))
            self.assertEqual(env["D2R_FRAME_TRACE"], "f.csv")

    def test_validate_geometry_requires_strict_16_by_9(self):
        self.assertEqual(runner.validate_geometry("1600x900x24"), (1600, 900, 24))
        self.assertEqual(runner.validate_geometry("800x450"), (800, 450, 24))
        self.assertEqual(runner.validate_geometry("1920x1080x24"), (1920, 1080, 24))

        for bad in ("800x600x24", "1024x768", "1280x800x24", "1600x900x8", "invalid"):
            with self.assertRaises(ValueError, msg=bad):
                runner.validate_geometry(bad)

    def test_validate_display_rejects_host_display_zero(self):
        self.assertEqual(runner.validate_display(":96"), ":96")
        with self.assertRaises(ValueError):
            runner.validate_display(":0")
        with self.assertRaises(ValueError):
            runner.validate_display("localhost:96")

    def test_game_dir_and_cache_dir_must_be_separate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / "retail"
            nested = game / "cache"
            other = root / "cache"
            nested.mkdir(parents=True)
            other.mkdir()

            # Identical directory rejected
            with self.assertRaises(ValueError):
                runner.validate_game_dirs(game, game)
            # Cache nested inside read-only game dir rejected
            with self.assertRaises(ValueError):
                runner.validate_game_dirs(game, nested)
            # Distinct dirs accepted
            g, c = runner.validate_game_dirs(game, other)
            self.assertNotEqual(g, c)

    def test_pactl_matcher_never_matches_unrelated_apps_and_catches_game_streams(self):
        # Zero matches on Firefox, Spotify, mpv, Chromium/Discord
        self.assertEqual(runner.find_game_audio_streams(DETAILED_PACTL_NON_GAME), [])

        # Matches ONLY Sink Input #42 (d2r-client) and ignores Firefox/Spotify/mpv/Chromium
        matches = runner.find_game_audio_streams(DETAILED_PACTL_WITH_GAME)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].index, "42")
        self.assertEqual(matches[0].binary, "d2r-client")

        # Short format: ignores non-game lines, catches wine/diablo/d2r
        short_out = (
            "10\t0\t22\tprotocol-native.c\tfirefox\n"
            "11\t0\t23\tprotocol-native.c\tspotify\n"
            "12\t0\t24\tprotocol-native.c\tmpv\n"
            "55\t0\t25\tprotocol-native.c\twine64-preloader\n"
        )
        short_matches = runner.find_game_audio_streams(short_out)
        self.assertEqual([m.index for m in short_matches], ["55"])

    def test_teardown_order_stops_client_before_server_before_xvfb(self):
        events: list[str] = []
        cli = _FakeProc("d2r-client", events)
        srv = _FakeProc("d2-server", events)
        gw = _FakeProc("d2-gateway", events)
        xvfb = _FakeProc("Xvfb", events)

        stopped = runner.teardown_processes(client=cli, server=srv, gateway=gw, xvfb=xvfb)
        self.assertEqual(stopped, ["d2r-client", "d2-server", "d2-gateway", "Xvfb"])
        self.assertEqual(
            [e for e in events if e.startswith("terminate:")],
            ["terminate:d2r-client", "terminate:d2-server", "terminate:d2-gateway", "terminate:Xvfb"],
        )

    def test_cli_dry_run_outputs_exact_plan_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / "game"
            cache = root / "cache"
            run = root / "run"
            game.mkdir()
            cache.mkdir()

            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                rc = runner.main(
                    [
                        "--client-bin",
                        str(root / "d2r-client"),
                        "--game-dir",
                        str(game),
                        "--cache-dir",
                        str(cache),
                        "--run-dir",
                        str(run),
                        "--dry-run",
                        "--",
                        "--d2r",
                        "realm",
                    ]
                )
            self.assertEqual(rc, 0, stderr.getvalue())
            plan = json.loads(stdout.getvalue())
            self.assertTrue(plan["dry_run"])
            self.assertEqual(plan["geometry"], "1600x900x24")
            self.assertEqual(plan["teardown_order"], ["d2r-client", "d2-server", "Xvfb"])
            self.assertEqual(plan["enforced_env"]["D2R_AUDIO"], "0")
            self.assertEqual(plan["enforced_env"]["D2R_AUDIO_OFFLINE"], "44100")
            self.assertEqual(plan["enforced_env"]["MESA_VK_WSI_DEBUG"], "sw")

    def test_audit_game_audio_warns_on_nonzero_pactl_exit(self):
        class _FailPactl:
            returncode = 1
            stdout = ""
            stderr = "Connection failure: Connection refused"

        stderr = io.StringIO()
        with redirect_stderr(stderr):
            matches = runner.audit_game_audio("test", runner=lambda *a, **kw: _FailPactl())
        self.assertEqual(matches, [])
        self.assertIn("warning: pactl exited 1", stderr.getvalue())

    def test_main_returns_nonzero_when_client_crashes(self):
        from unittest import mock

        class _CrashedProc(_FakeProc):
            def __init__(self, label: str, log: list[str], rc: int):
                super().__init__(label, log, alive=False)
                self._rc = rc

            def poll(self):
                return self._rc

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            game = root / "game"
            cache = root / "cache"
            run = root / "run"
            game.mkdir()
            cache.mkdir()
            events: list[str] = []
            procs = [_FakeProc("Xvfb", events), _CrashedProc("d2r-client", events, 101)]

            stderr = io.StringIO()
            with (
                mock.patch.object(runner, "audit_game_audio", return_value=[]),
                mock.patch.object(runner, "wait_for_x11_socket"),
                mock.patch.object(runner.subprocess, "Popen", side_effect=procs),
                redirect_stderr(stderr),
            ):
                rc = runner.main(
                    [
                        "--client-bin",
                        str(root / "d2r-client"),
                        "--game-dir",
                        str(game),
                        "--cache-dir",
                        str(cache),
                        "--run-dir",
                        str(run),
                        "--duration",
                        "1",
                    ]
                )
            self.assertEqual(rc, 1)
            self.assertIn("d2r-client exited prematurely with code 101", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
