import pathlib
import subprocess
import unittest
import json
import tempfile
import shutil
ROOT = pathlib.Path(__file__).resolve().parents[1]

class QualityGateTests(unittest.TestCase):
    def test_default_gate_fails_closed(self):
        result = subprocess.run(['bash', str(ROOT / '.ai/scripts/quality-gate.sh')], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('test_command', result.stderr + result.stdout)
