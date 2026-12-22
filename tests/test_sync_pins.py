"""Unit tests for tools/sync_pins.py (two-pass Cargo.toml git pin synchronizer)."""
from __future__ import annotations

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tools import sync_pins


def _git_init_and_commit(repo: Path, files: dict[str, str], msg: str = "init") -> str:
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test Bot"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", msg], cwd=repo, check=True)
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()


class TestSyncPins(unittest.TestCase):
    def test_two_pass_check_and_apply_across_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            proto_sha = _git_init_and_commit(ws / "d2-proto", {"Cargo.toml": '[package]\nname = "d2-proto"\n'})
            old_rev = "0" * 40
            engine_cargo = (
                "[workspace.dependencies]\n"
                f'd2-tables = {{ git = "https://github.com/5andr0/d2-proto.git", rev = "{old_rev}" }}\n'
                'unrelated = { git = "https://github.com/other/repo.git", rev = "1111111111111111111111111111111111111111" }\n'
            )
            engine_sha1 = _git_init_and_commit(ws / "d2r-engine", {"Cargo.toml": engine_cargo})
            server_cargo = (
                "[dependencies]\n"
                f'd2-save = {{ git = "https://github.com/5andr0/d2-proto.git", rev = "{old_rev}" }}\n'
            )
            _git_init_and_commit(ws / "d2-server", {"Cargo.toml": server_cargo})
            client_cargo = (
                "[dependencies]\n"
                f'd2-mod = {{ git = "https://github.com/5andr0/d2-proto.git", rev = "{old_rev}" }}\n'
                '[target.\'cfg(unix)\'.dependencies]\n'
                f'd2r-map = {{ git = "https://github.com/5andr0/d2r-engine.git", rev = "{old_rev}" }}\n'
            )
            _git_init_and_commit(ws / "d2r-client", {"Cargo.toml": client_cargo})

            fork_base = "https://github.com/example-org"

            # Pass 1 --check: detects all 3 stale consumers -> exit 1
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sync_pins.main([
                    "--workspace", str(ws),
                    "--remote-url-base", fork_base,
                    "--check",
                ])
            self.assertEqual(rc, 1)
            self.assertIn("d2-server/Cargo.toml", buf.getvalue())
            self.assertIn("d2r-engine/Cargo.toml", buf.getvalue())
            self.assertIn("d2r-client/Cargo.toml", buf.getvalue())

            # Pass 1 --apply: updates all 3 consumers -> exit 0
            with redirect_stdout(io.StringIO()):
                rc_apply = sync_pins.main([
                    "--workspace", str(ws),
                    "--remote-url-base", fork_base,
                    "--apply",
                ])
            self.assertEqual(rc_apply, 0)
            new_engine = (ws / "d2r-engine" / "Cargo.toml").read_text(encoding="utf-8")
            self.assertIn(f'git = "{fork_base}/d2-proto.git"', new_engine)
            self.assertIn(f'rev = "{proto_sha}"', new_engine)
            self.assertIn("https://github.com/other/repo.git", new_engine)  # untouched

            # Verify --check is now clean (exit 0)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    sync_pins.main(["--workspace", str(ws), "--remote-url-base", fork_base, "--check"]),
                    0,
                )

            # Pass 2: commit updated d2r-engine, then rerun to update d2r-client to new engine HEAD
            subprocess.run(["git", "add", "Cargo.toml"], cwd=ws / "d2r-engine", check=True)
            subprocess.run(["git", "commit", "-q", "-m", "sync proto"], cwd=ws / "d2r-engine", check=True)
            engine_sha2 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ws / "d2r-engine", text=True).strip()
            self.assertNotEqual(engine_sha1, engine_sha2)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = sync_pins.main(["--workspace", str(ws), "--remote-url-base", fork_base, "--check"])
            self.assertEqual(rc2, 1)
            self.assertEqual(buf2.getvalue().strip(), "d2r-client/Cargo.toml")

            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    sync_pins.main(["--workspace", str(ws), "--remote-url-base", fork_base, "--apply"]),
                    0,
                )
            new_client = (ws / "d2r-client" / "Cargo.toml").read_text(encoding="utf-8")
            self.assertIn(f'rev = "{engine_sha2}"', new_client)

    def test_preserve_git_url_when_remote_url_base_omitted_and_reject_missing_rev(self) -> None:
        text = '[dependencies]\nd2-mod = { git = "https://github.com/5andr0/d2-proto.git", rev = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }\n'
        rewritten = sync_pins.rewrite(text, {"d2-proto": "b" * 40}, remote_url_base=None)
        self.assertIn('git = "https://github.com/5andr0/d2-proto.git"', rewritten)
        self.assertIn('rev = "' + "b" * 40 + '"', rewritten)

        no_rev = '[dependencies]\nd2-mod = { git = "https://github.com/5andr0/d2-proto.git", branch = "main" }\n'
        with self.assertRaises(ValueError):
            sync_pins.rewrite(no_rev, {"d2-proto": "b" * 40}, remote_url_base=None)


if __name__ == "__main__":
    unittest.main()
