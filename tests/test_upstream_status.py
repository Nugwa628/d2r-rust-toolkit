"""Unit tests for status/upstream-vs-fork.json and tools/check_upstream_status.py."""

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS_FILE = ROOT / "status" / "upstream-vs-fork.json"
SCRIPT = ROOT / "tools" / "check_upstream_status.py"

sys.path.insert(0, str(ROOT / "tools"))
import check_upstream_status as mod  # noqa: E402


class UpstreamStatusCatalogTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(STATUS_FILE.read_text(encoding="utf-8"))

    def test_schema_is_valid(self):
        errors = mod.validate_catalog(self.data)
        self.assertEqual(errors, [])

    def test_exact_pr_counts_and_repo_breakdown(self):
        prs = self.data["upstream_prs"]
        self.assertEqual(len(prs), 46)
        self.assertEqual(sum(1 for e in prs if e["status"] == "merged"), 4)
        self.assertEqual(sum(1 for e in prs if e["status"] == "open"), 41)
        self.assertEqual(sum(1 for e in prs if e["status"] == "closed"), 1)

        by_repo = {}
        for entry in prs:
            by_repo[entry["repo"]] = by_repo.get(entry["repo"], 0) + 1
        self.assertEqual(
            by_repo,
            {
                "d2-proto": 3,
                "d2-server": 5,
                "d2r-engine": 26,
                "d2r-client": 12,
            },
        )

    def test_fork_capabilities_present_and_key_slugs_covered(self):
        caps = self.data["fork_capabilities"]
        self.assertGreaterEqual(len(caps), 9)
        slugs = {e["slug"] for e in caps}
        for required_slug in (
            "data-profile-d2r34-extended",
            "game-rules-and-runtime-profile",
            "asset-overlays-vfs",
            "wasm-100m-fuel-and-64mib",
            "seven-opt-in-server-builtins",
            "quic-multinode-realm-and-pg16",
            "d2r-mod-launcher-suite",
            "strict-vsync-present-mode-fifo",
            "quick-cast-belt-and-f1-f8-keybinds",
        ):
            self.assertIn(required_slug, slugs)

    def test_validator_catches_bad_entries(self):
        bad = json.loads(json.dumps(self.data))
        bad["upstream_prs"].append(dict(bad["upstream_prs"][0]))
        errors = mod.validate_catalog(bad)
        self.assertTrue(any("duplicate PR" in e for e in errors))

        bad_status = json.loads(json.dumps(self.data))
        bad_status["upstream_prs"][0]["status"] = "unknown"
        errors = mod.validate_catalog(bad_status)
        self.assertTrue(any("status must be one of" in e for e in errors))

        bad_cap = json.loads(json.dumps(self.data))
        bad_cap["fork_capabilities"][0]["pr"] = 99
        errors = mod.validate_catalog(bad_cap)
        self.assertTrue(any("pr must be null" in e for e in errors))

    def test_cli_json_and_filters(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--json", "--repo", "d2r-client", "--status", "merged"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["valid"])
        self.assertEqual(payload["counts"]["upstream_prs"], 3)
        self.assertEqual(payload["counts"]["merged"], 3)
        self.assertEqual(payload["counts"]["open"], 0)
        self.assertEqual(payload["counts"]["fork_capabilities"], 0)
        self.assertEqual([p["pr"] for p in payload["upstream_prs"]], [1, 2, 3])

    def test_cli_filter_fork_only_status(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(["--json", "--status", "fork_only"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["counts"]["upstream_prs"], 0)
        self.assertGreaterEqual(payload["counts"]["fork_capabilities"], 9)

    def test_cli_unknown_repo_exits_2(self):
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            rc = mod.main(["--repo", "no-such-repo"])
        self.assertEqual(rc, 2)
        self.assertIn("unknown repo filter", err_buf.getvalue())

    def test_cli_subprocess_default_summary(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Upstream PRs: 46 (merged: 4, open: 41, closed: 1)", proc.stdout)
        self.assertIn("d2r-engine", proc.stdout)
        self.assertIn("d2r-client", proc.stdout)


if __name__ == "__main__":
    unittest.main()
