"""Run the same backend walkthrough that the presenter will use."""

from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]


class BackendDemoTests(unittest.TestCase):
    def test_backend_demo_completes_in_a_fresh_database(self):
        result = subprocess.run(
            [sys.executable, "-m", "app.backend.demo"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DEMO PASSED", result.stdout)
