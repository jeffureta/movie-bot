from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from moviebot.cli import main


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()

    def test_available_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test.db")
            code, out = self._run_cli(["available", "--transport", "mock", "--db", db_path, "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertTrue(payload["ok"])
            self.assertIsInstance(payload["data"], list)
            self.assertGreater(len(payload["data"]), 0)

            code_md, out_md = self._run_cli(["available", "--transport", "mock", "--db", db_path])
            self.assertEqual(code_md, 0)
            self.assertIn("Aurora Protocol", out_md)
            self.assertIn("Netflix ->", out_md)

    def test_search_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test.db")
            code, out = self._run_cli(["search", "Aurora", "--transport", "mock", "--db", db_path, "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertTrue(payload["ok"])
            self.assertEqual(len(payload["data"]), 1)
            self.assertEqual(payload["data"][0]["movie"]["title"], "Aurora Protocol")

    def test_diff_error_then_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test.db")
            code_err, out_err = self._run_cli(["diff", "--transport", "mock", "--db", db_path, "--json"])
            self.assertNotEqual(code_err, 0)
            err_payload = json.loads(out_err)
            self.assertFalse(err_payload["ok"])
            self.assertEqual(err_payload["error_code"], "NO_DATA")

            self._run_cli(["available", "--transport", "mock", "--db", db_path, "--json"])
            code_ok, out_ok = self._run_cli(["diff", "--transport", "mock", "--db", db_path, "--json"])
            self.assertEqual(code_ok, 0)
            ok_payload = json.loads(out_ok)
            self.assertTrue(ok_payload["ok"])

    def test_status_platforms_countries(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test.db")
            code_s, out_s = self._run_cli(["status", "--transport", "mock", "--db", db_path, "--json"])
            self.assertEqual(code_s, 0)
            self.assertTrue(json.loads(out_s)["ok"])

            code_p, out_p = self._run_cli(["platforms", "--json"])
            self.assertEqual(code_p, 0)
            self.assertTrue(json.loads(out_p)["ok"])

            code_c, out_c = self._run_cli(["countries", "--json"])
            self.assertEqual(code_c, 0)
            self.assertTrue(json.loads(out_c)["ok"])

    def test_module_entrypoint(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "moviebot", "status", "--transport", "mock", "--db", ":memory:", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])


if __name__ == "__main__":
    unittest.main()
