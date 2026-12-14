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
            'if [[ " $* " == *" port dashboard 4322 "* ]]; then\n'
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
        launcher = getattr(self, 'launcher', ROOT / 'ai-council')
        return subprocess.run(
            [str(launcher), command, *args],
            cwd=launcher.parent,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_ui_starts_cao_and_dashboard(self):
        repo = self.use_fake_host_broker()
        result = self.run_launcher('ui')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('council bash -lc', calls)
        self.assertIn('dashboard bash -lc', calls)
        script = (ROOT / 'tools/start_council.sh').read_text()
        self.assertIn('tools.cao_private_server --host 0.0.0.0 --port 9889', script)
        self.assertNotIn('python3 -m tools.council_dashboard', script)
        dashboard = (ROOT / 'tools/start_dashboard.sh').read_text()
        self.assertIn('python3 -m tools.council_dashboard', dashboard)
        self.assertIn('CAO_MEMORY_ENABLED=false', script)

    def test_ui_background_starts_cao_and_dashboard(self):
        repo = self.use_fake_host_broker()
        result = self.run_launcher('ui-background')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('council bash -lc', calls)
        self.assertIn('dashboard bash -lc', calls)
        script = (ROOT / 'tools/start_council.sh').read_text()
        self.assertIn('tools.cao_private_server --host 0.0.0.0 --port 9889', script)
        self.assertNotIn('python3 -m tools.council_dashboard', script)
        dashboard = (ROOT / 'tools/start_dashboard.sh').read_text()
        self.assertIn('python3 -m tools.council_dashboard', dashboard)
        self.assertIn('CAO_MEMORY_ENABLED=false', script)
        self.assertIn('http://127.0.0.1:49737', result.stdout)

    def use_fake_host_broker(self):
        import shutil
        repo = pathlib.Path(self.tmp.name) / 'repo'
        repo.mkdir()
        self.launcher = repo / 'ai-council'
        shutil.copy2(ROOT / 'ai-council', self.launcher)
        home = pathlib.Path(self.tmp.name) / 'home'
        self.env['HOME'] = str(home)
        python = self.bin / 'python3'
        python.write_text(r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$PYTHON_LOG"
if [[ " $* " == *"council_host_jobs.py"* ]]; then
  root=''
  while [[ $# -gt 0 ]]; do
    if [[ "$1" == --root ]]; then root="$2"; shift 2; else shift; fi
  done
  mkdir -p "$HOME/.config/ai-council"
  printf '{"pid":%s,"port":45678}\n' "$$" > "$HOME/.config/ai-council/broker-test.json"
  printf 'test-host-token\n' > "$HOME/.config/ai-council/broker-test-token"
  while true; do /bin/sleep 60; done
fi
script="$(cat)"
if [[ "$*" == *"hostJobPort"* ]]; then
  [[ "$script" == *"\"hostJobPort\":$HOST_JOB_PORT"* ]] && exit 0 || exit 1
fi
if [[ "$script" == *"print('aicouncil-"* ]]; then
  echo aicouncil-test
elif [[ "$script" == *"type(pid) is int"* ]]; then
  content="$(<"$2")"
  pid="${content#*\"pid\":}"
  echo "${pid%%[^0-9]*}"
elif [[ "$script" == *"value.get('port')"* ]]; then
  echo 45678
elif [[ "$script" == *"read_text().strip()"* ]]; then
  echo test-host-token
fi
''')
        python.chmod(0o755)
        self.env['PYTHON_LOG'] = str(pathlib.Path(self.tmp.name) / 'host-python-calls')
        (self.bin / 'docker').write_text(
            '#!/usr/bin/env bash\n'
            'printf \'%s token=%s\\n\' "$*" "${HOST_JOB_TOKEN:-}" >> "$CALL_LOG"\n'
            'if [[ " $* " == *"/health"* ]]; then exit "${CAO_HEALTH_EXIT:-1}"; fi\n'
            'if [[ " $* " == *" port dashboard 4322 "* ]]; then echo 127.0.0.1:49737; fi\n'
            'if [[ " $* " == *".cao-token"* ]]; then echo fake-cao-token; fi\n'
        )
        (self.bin / 'docker').chmod(0o755)
        (self.bin / 'sleep').write_text('#!/usr/bin/env bash\n/bin/sleep "$@"\n')
        (self.bin / 'sleep').chmod(0o755)
        return repo

    def cleanup_fake_host_broker(self, repo):
        import json
        import signal
        metadata = json.loads((pathlib.Path(self.env['HOME']) / '.config/ai-council/broker-test.json').read_text())
        self.addCleanup(os.kill, metadata['pid'], signal.SIGTERM)

    def test_ui_starts_host_broker_and_forwards_token_without_argument_exposure(self):
        repo = self.use_fake_host_broker()
        result = self.run_launcher('ui-background')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('tools/council_host_jobs.py', pathlib.Path(self.env['PYTHON_LOG']).read_text())
        self.assertIn('exec --env CAO_AUTH_LOCAL_TOKEN --env HOST_JOB_TOKEN --env HOST_JOB_PORT', calls)
        self.assertIn('dashboard bash -lc', calls)
        self.assertNotIn('exec --env HOST_JOB_TOKEN council', calls)
        self.assertNotIn('--env HOST_JOB_TOKEN=test-host-token', calls)
        self.assertFalse((repo / '.ai/council/runtime/host-jobs.json').exists())

    def test_ui_reuses_healthy_dashboard_without_duplicate_provider_launch(self):
        repo = self.use_fake_host_broker()
        curl = self.bin / 'curl'
        curl.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' \'{"hostJobPort":45678}\'\n')
        curl.chmod(0o755)
        self.env['CAO_HEALTH_EXIT'] = '0'
        result = self.run_launcher('ui-background')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('tools/start_council.sh', self.calls.read_text())
        self.assertNotIn('tools/start_dashboard.sh', self.calls.read_text())

    def test_ui_healthy_dashboard_recovers_dead_cao_without_duplicate_dashboard(self):
        repo = self.use_fake_host_broker()
        curl = self.bin / 'curl'
        curl.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' \'{"hostJobPort":45678}\'\n')
        curl.chmod(0o755)
        result = self.run_launcher('ui-background')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('tools/start_council.sh', calls)
        self.assertNotIn('tools/start_dashboard.sh', calls)

    def test_ui_restarts_dashboard_when_broker_port_changes(self):
        repo = self.use_fake_host_broker()
        curl = self.bin / 'curl'
        curl.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' \'{"hostJobPort":99999}\'\n')
        curl.chmod(0o755)
        self.env['CAO_HEALTH_EXIT'] = '0'
        result = self.run_launcher('ui-background')
        self.cleanup_fake_host_broker(repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls.read_text()
        self.assertIn('dashboard-launcher.pid', calls)
        self.assertIn('tools/start_dashboard.sh', calls)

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

    def test_provision_command_delegates_all_actions_to_host_controller(self):
        python = self.bin / 'python3'
        log = self.tmp.name + '/provision-python-calls'
        python.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$PYTHON_LOG"\n')
        python.chmod(0o755)
        self.env['PYTHON_LOG'] = log
        for action in ('preview', '--apply', '--status', '--reconcile'):
            with self.subTest(action=action):
                args = ['--owner', 'alice', '--name', 'demo', '--template', 'owner/template', '--path', '/tmp/demo']
                if action != 'preview':
                    args.append(action)
                result = self.run_launcher('provision', *args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = pathlib.Path(log).read_text()
        self.assertEqual(calls.count('tools/council_provision.py'), 4)
        for action in ('--apply', '--status', '--reconcile'):
            self.assertIn(action, calls)
        self.assertEqual(self.calls.read_text(), '')

    def test_github_app_command_delegates_all_actions_to_host_controller(self):
        python = self.bin / 'python3'
        log = self.tmp.name + '/github-app-python-calls'
        python.write_text('#!/usr/bin/env bash\nprintf \'%s\n\' "$*" >> "$PYTHON_LOG"\n')
        python.chmod(0o755)
        self.env['PYTHON_LOG'] = log
        for action in (
            'preview', 'register', 'adopt', 'install', 'doctor', 'activate',
            'rotate', 'revoke', 'reinstall', 'pat-preview', 'pat-accept', 'pat-revoke',
        ):
            with self.subTest(action=action):
                result = self.run_launcher('github-app', action, '--repository', 'owner/name')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = pathlib.Path(log).read_text()
        self.assertEqual(calls.count('tools/council_github_app.py'), 12)
        for action in ('preview', 'register', 'adopt', 'install', 'doctor', 'activate', 'rotate', 'revoke', 'reinstall', 'pat-preview', 'pat-accept', 'pat-revoke'):
            self.assertIn(action, calls)
        self.assertEqual(self.calls.read_text(), '')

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
