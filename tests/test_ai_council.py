import os
import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class CockpitLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.bin = root / 'bin'
        self.bin.mkdir()
        self.calls = root / 'docker-calls'
        self.calls.write_text('')
        docker = self.bin / 'docker'
        docker.write_text(
            '#!/usr/bin/env bash\n'
            'printf \'%s\\n\' "$*" >> "$CALL_LOG"\n'
            'if [[ " $* " == *" port council 4322 "* ]]; then\n'
            '  echo 127.0.0.1:49737\n'
            'fi\n'
        )
        docker.chmod(0o755)
        sleep = self.bin / 'sleep'
        sleep.write_text('#!/usr/bin/env bash\nexit 0\n')
        sleep.chmod(0o755)
        self.env = os.environ.copy()
        self.env['CALL_LOG'] = str(self.calls)
        self.env['PATH'] = f'{self.bin}:{self.env["PATH"]}'

    def run_launcher(self, command, *args):
        return subprocess.run(
            [str(ROOT / 'ai-council'), command, *args],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_ui_starts_cao_and_dashboard(self):
        result = self.run_launcher('ui')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('tools/start_council.sh', calls)
        script = (ROOT / 'tools/start_council.sh').read_text()
        self.assertIn('tools.cao_private_server --host 127.0.0.1 --port 9889', script)
        self.assertIn('python3 -m tools.council_dashboard', script)
        self.assertIn('CAO_MEMORY_ENABLED=false', script)

    def test_ui_background_starts_cao_and_dashboard(self):
        result = self.run_launcher('ui-background')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('tools/start_council.sh', calls)
        script = (ROOT / 'tools/start_council.sh').read_text()
        self.assertIn('tools.cao_private_server --host 127.0.0.1 --port 9889', script)
        self.assertIn('python3 -m tools.council_dashboard', script)
        self.assertIn('CAO_MEMORY_ENABLED=false', script)
        self.assertIn('http://127.0.0.1:49737', result.stdout)

    def test_automation_commands_delegate_to_the_python_module(self):
        python = self.bin / 'python3'
        log = self.tmp.name + '/python-calls'
        python.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$PYTHON_LOG"\n')
        python.chmod(0o755)
        self.env['PYTHON_LOG'] = log
        for args in (
            ('next',), ('implement', 'owner/name#2'), ('review', 'owner/name#2', '--change', 'add-focused'),
        ):
            with self.subTest(args=args):
                result = self.run_launcher(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = pathlib.Path(log).read_text()
        self.assertIn('tools/council_automation.py', calls)
        self.assertIn('next', calls)
        self.assertIn('implement owner/name#2', calls)
        self.assertIn('review owner/name#2 --change add-focused', calls)

    def test_bootstrap_command_delegates_to_the_bootstrap_module(self):
        python = self.bin / 'python3'
        log = self.tmp.name + '/bootstrap-python-calls'
        python.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$PYTHON_LOG"\n')
        python.chmod(0o755)
        self.env['PYTHON_LOG'] = log
        result = self.run_launcher('bootstrap', 'status')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = pathlib.Path(log).read_text()
        self.assertIn('tools/council_bootstrap.py', calls)
        self.assertIn('host status', calls)


if __name__ == '__main__':
    unittest.main()
