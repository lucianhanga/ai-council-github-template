import pathlib
import subprocess
import unittest
import json
import tempfile
import shutil
ROOT = pathlib.Path(__file__).resolve().parents[1]

class QualityGateTests(unittest.TestCase):
    def test_default_gate_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            script = root / '.ai/scripts/quality-gate.sh'
            script.parent.mkdir(parents=True)
            shutil.copy2(ROOT / '.ai/scripts/quality-gate.sh', script)
            config = root / '.ai/council/project.json'
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({'schema': 1, 'profile': 'unconfigured', 'test_command': ''}))
            result = subprocess.run(['bash', str(script)], cwd=root, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('test_command', result.stderr + result.stdout)
