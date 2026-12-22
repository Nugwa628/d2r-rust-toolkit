"""Unit tests for tools/run_golden.py and tools/emit_common.h."""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tools import run_golden


def _init_git_repo(path: Path) -> str:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test Bot"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=path, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip()
    return sha[:8]


class TestRunGolden(unittest.TestCase):
    def test_include_dir_and_read_only_oracle_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            oracle = base / "oracle"
            (oracle / "sub_a").mkdir(parents=True)
            (oracle / "sub_b").mkdir(parents=True)
            resolved = run_golden.resolve_include_dirs(oracle, ["sub_a", "sub_b"])
            self.assertEqual(resolved, [(oracle / "sub_a").resolve(), (oracle / "sub_b").resolve()])

            with self.assertRaises(run_golden.GoldenError):
                run_golden.resolve_include_dirs(oracle, ["does_not_exist"])

            # Scratch dir inside oracle root must be refused
            err = io.StringIO()
            with redirect_stderr(err):
                rc = run_golden.main([
                    "--oracle-root", str(oracle),
                    "--scratch-dir", str(oracle / "scratch"),
                    "--out-dir", str(base / "out"),
                    "sample",
                ])
            self.assertEqual(rc, 2)
            self.assertIn("read-only oracle root", err.getvalue())

    @unittest.skipUnless(shutil.which("g++"), "g++ compiler not installed")
    def test_compile_emit_and_check_drift_with_repeatable_include_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            oracle = base / "oracle"
            (oracle / "rules_a").mkdir(parents=True)
            (oracle / "rules_b").mkdir(parents=True)
            (oracle / "rules_a" / "alpha.h").write_text("inline int alpha_fn(int x) { return x * 2; }\n", encoding="utf-8")
            (oracle / "rules_b" / "beta.h").write_text("inline int beta_fn(int x) { return x + 3; }\n", encoding="utf-8")
            expected_sha = _init_git_repo(oracle)

            emitters = base / "emitters"
            emitters.mkdir()
            (emitters / "sample_rule_emit.cpp").write_text(
                '#include "emit_common.h"\n'
                '#include "alpha.h"\n'
                '#include "beta.h"\n'
                "int main() {\n"
                '    golden::write_oracle_header(golden::oracle_sha, "rules_a/alpha.h");\n'
                '    golden::write_header("x", "val");\n'
                "    for (int x = 0; x < 3; ++x) {\n"
                "        golden::write_row(x, alpha_fn(x) + beta_fn(x));\n"
                "    }\n"
                "    return 0;\n"
                "}\n",
                encoding="utf-8",
            )

            scratch = base / "scratch"
            out_dir = base / "golden_out"
            common_args = [
                "--oracle-root", str(oracle),
                "--scratch-dir", str(scratch),
                "--out-dir", str(out_dir),
                "--emitters-dir", str(emitters),
                "--include-dir", "rules_a",
                "--include-dir", "rules_b",
                "--all",
            ]

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = run_golden.main(common_args)
            self.assertEqual(rc, 0, buf.getvalue())

            tsv_path = out_dir / "sample_rule.tsv"
            lines = tsv_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], f"# oracle {expected_sha} rules_a/alpha.h")
            self.assertEqual(lines[1], "x\tval")
            self.assertEqual(lines[2:], ["0\t3", "1\t6", "2\t9"])

            # --check passes with zero drift
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = run_golden.main(common_args + ["--check"])
            self.assertEqual(rc2, 0, buf2.getvalue())

            # Mutate committed TSV -> --check exits 1 and prints unified diff
            tsv_path.write_text(lines[0] + "\nx\tval\n0\t999\n", encoding="utf-8")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc3 = run_golden.main(common_args + ["--check"])
            self.assertEqual(rc3, 1)
            self.assertIn("DRIFT sample_rule", err.getvalue())
            self.assertIn("0\t999", err.getvalue())


if __name__ == "__main__":
    unittest.main()
