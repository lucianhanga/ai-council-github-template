import importlib
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from tools import council_review, council_runs


def bind_discovery(state, root, terminal_id='abc12345', incarnation='inc-1'):
    state['providerRuns']['discovery'] = {
        'terminalId': terminal_id, 'session': 'cao-bootstrap-discovery',
        'incarnation': incarnation, 'provider': 'kimi_cli', 'worktree': str(root.resolve()),
    }


class BootstrapStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_bootstrap'), 'bootstrap module is missing')
        self.model = importlib.import_module('tools.council_bootstrap')

    def test_state_round_trip_is_bounded_and_excludes_provider_content(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        self.model.write_state(self.root, state)
        loaded = self.model.load_state(self.root)
        self.assertEqual(loaded['name'], 'Post-it Wall')
        self.assertEqual(loaded['stage'], 'discovery')
        self.assertEqual(loaded['status'], 'ready')
        self.assertEqual(loaded['artifacts'], {})
        self.assertEqual(self.model.bootstrap_path(self.root).stat().st_mode & 0o777, 0o600)
        public = self.model.public_state(loaded)
        self.assertNotIn('description', public)
        self.assertNotIn('prompt', json.dumps(public))
        self.assertNotIn('rawOutput', json.dumps(public))

    def test_late_artifact_is_adopted_without_provider_redispatch(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        state['status'] = 'failed'
        state['sessions']['discovery'] = 'cao-bootstrap-discovery'
        bind_discovery(state, self.root)
        self.model.write_state(self.root, state)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Late but valid vision\n')
        options = {
            'terminal_lister': lambda session: [{'id': 'abc12345'}],
            'terminal_reader': lambda terminal: {
                'id': terminal, 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                'session_incarnation_id': 'inc-1', 'status': 'completed',
            },
            'working_directory_reader': lambda terminal: {'working_directory': str(self.root.resolve())},
        }
        with mock.patch.object(self.model, 'run_provider', side_effect=AssertionError('provider redispatched')):
            try:
                result = self.model.generate_artifact(
                    self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                    'Do not resend', options, allow_late=True,
                )
            except TypeError as error:
                self.fail(f'late adoption is not implemented: {error}')
        self.assertEqual(result, artifact.resolve())
        self.assertEqual(state['artifacts']['docs/product/vision.md'], self.model.artifact_digest(artifact))
        self.assertEqual(self.model.load_state(self.root)['artifacts']['docs/product/vision.md'], self.model.artifact_digest(artifact))

    def test_run_inception_adopts_late_artifact_and_does_not_redispatch_discovery(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        state['status'] = 'failed'
        state['sessions']['discovery'] = 'cao-bootstrap-discovery'
        bind_discovery(state, self.root)
        self.model.write_state(self.root, state)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Late but valid vision\n')
        current = {
            'id': 'abc12345', 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
            'session_incarnation_id': 'inc-1', 'status': 'completed',
        }
        calls = []
        with mock.patch.object(self.model, 'default_working_directory_reader', return_value={'working_directory': str(self.root.resolve())}), \
                mock.patch.object(self.model, 'run_provider', side_effect=self.model.BootstrapError('stop before architecture')) as provider:
            with self.assertRaises(self.model.BootstrapError):
                self.model.run_inception(
                    self.root, terminal_lister=lambda session: [{'id': 'abc12345'}],
                    terminal_reader=lambda terminal: current,
                )
            calls.append(provider.call_args.args[1])
        self.assertEqual(calls, ['architecture'])
        self.assertEqual(self.model.load_state(self.root)['artifacts']['docs/product/vision.md'], self.model.artifact_digest(artifact))

    def test_late_artifact_rejects_changed_terminal_incarnation(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        state['status'] = 'failed'
        state['sessions']['discovery'] = 'cao-bootstrap-discovery'
        bind_discovery(state, self.root)
        self.model.write_state(self.root, state)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Late vision\n')
        options = {
            'terminal_lister': lambda session: [{'id': 'abc12345'}],
            'terminal_reader': lambda terminal: {
                'id': terminal, 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                'session_incarnation_id': 'replacement-incarnation', 'status': 'completed',
            },
            'working_directory_reader': lambda terminal: {'working_directory': str(self.root.resolve())},
        }
        with mock.patch.object(self.model, 'run_provider') as provider:
            with self.assertRaises((self.model.BootstrapError, ValueError)):
                self.model.generate_artifact(
                    self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                    'Do not resend', options, allow_late=True,
                )
        provider.assert_not_called()

    def test_late_artifact_rejects_changed_terminal_id(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        state['status'] = 'failed'
        state['sessions']['discovery'] = 'cao-bootstrap-discovery'
        bind_discovery(state, self.root)
        self.model.write_state(self.root, state)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Late vision\n')
        options = {
            'terminal_lister': lambda session: [{'id': 'def67890'}],
            'terminal_reader': lambda terminal: {
                'id': terminal, 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                'session_incarnation_id': 'inc-1', 'status': 'completed',
            },
            'working_directory_reader': lambda terminal: {'working_directory': str(self.root.resolve())},
        }
        with mock.patch.object(self.model, 'run_provider') as provider:
            with self.assertRaises(self.model.BootstrapError):
                self.model.generate_artifact(
                    self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                    'Do not resend', options, allow_late=True,
                )
        provider.assert_not_called()
        self.assertEqual(self.model.load_state(self.root)['artifacts'], {})

    def test_late_artifact_rejects_legacy_unbound_identity(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        state['status'] = 'failed'
        state['sessions']['discovery'] = 'cao-bootstrap-discovery'
        state['providerRuns'] = {}
        self.model.write_state(self.root, state)
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Late vision\n')
        options = {
            'terminal_lister': lambda session: [{'id': 'abc12345'}],
            'terminal_reader': lambda terminal: {
                'id': terminal, 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                'session_incarnation_id': 'inc-1', 'status': 'completed',
            },
            'working_directory_reader': lambda terminal: {'working_directory': str(self.root.resolve())},
        }
        with self.assertRaises(self.model.BootstrapError):
            self.model.generate_artifact(
                self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                'Do not resend', options, allow_late=True,
            )
        self.assertEqual(self.model.load_state(self.root)['artifacts'], {})

    def test_late_artifact_rejects_regular_file_to_symlink_replacement(self):
        for replacement_kind in ('symlink', 'regular-file'):
            with self.subTest(replacement_kind=replacement_kind):
                root = self.root / replacement_kind
                root.mkdir()
                state = self.model.new_state('Post-it Wall', 'A local visual note wall')
                state['status'] = 'failed'
                state['sessions']['discovery'] = 'cao-bootstrap-discovery'
                bind_discovery(state, root)
                self.model.write_state(root, state)
                artifact = root / 'docs/product/vision.md'
                artifact.parent.mkdir(parents=True)
                artifact.write_text('# Original vision\n')
                replacement = root / 'replacement.md'
                replacement.write_text('# Replacement vision\n')
                options = {
                    'terminal_lister': lambda session: [{'id': 'abc12345'}],
                    'terminal_reader': lambda terminal: {
                        'id': terminal, 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                        'session_incarnation_id': 'inc-1', 'status': 'completed',
                    },
                    'working_directory_reader': lambda terminal: {'working_directory': str(root.resolve())},
                }
                original_fstat = os.fstat
                replaced = False

                def replace_after_open(descriptor):
                    nonlocal replaced
                    info = original_fstat(descriptor)
                    if not replaced and info.st_ino == artifact.stat().st_ino:
                        replaced = True
                        if replacement_kind == 'symlink':
                            artifact.unlink()
                            artifact.symlink_to(replacement)
                        else:
                            replacement.replace(artifact)
                    return info

                with mock.patch.object(self.model.os, 'fstat', side_effect=replace_after_open):
                    with self.assertRaises(self.model.BootstrapError):
                        self.model.generate_artifact(
                            root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                            'Do not resend', options, allow_late=True,
                        )
                self.assertTrue(replaced)
                self.assertEqual(self.model.load_state(root)['artifacts'], {})

    def test_terminal_identity_is_recorded_before_provider_polling(self):
        recorded = []
        current = {
            'id': 'abc12345', 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-session',
            'session_incarnation_id': 'inc-1', 'status': 'completed', 'worktree': str(self.root.resolve()),
        }
        self.model.run_provider(
            self.root, 'discovery', 'bootstrap-session', str(self.root), 'Prompt',
            runner=lambda arguments: None, terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=lambda terminal: current,
            identity_recorder=lambda identity: recorded.append(identity), poll_interval=0,
        )
        self.assertEqual(recorded[0]['terminalId'], 'abc12345')
        self.assertEqual(recorded[0]['incarnation'], 'inc-1')
        self.assertEqual(recorded[0]['session'], 'cao-bootstrap-session')

    def test_late_artifact_rejects_unverified_evidence_without_provider_calls(self):
        for case in ('missing', 'symlink', 'oversize', 'provider', 'session', 'incarnation', 'working-directory', 'processing'):
            with self.subTest(case=case):
                root = pathlib.Path(self.tmp.name) / case
                root.mkdir(parents=True)
                state = self.model.new_state('Post-it Wall', 'A local visual note wall')
                state['status'] = 'failed'
                state['sessions']['discovery'] = 'cao-bootstrap-discovery'
                bind_discovery(state, root)
                self.model.write_state(root, state)
                artifact = root / 'docs/product/vision.md'
                artifact.parent.mkdir(parents=True)
                if case != 'missing':
                    artifact.write_text('x' * (1024 * 1024 + 1) if case == 'oversize' else '# Vision\n')
                if case == 'symlink':
                    target = root / 'target.md'
                    target.write_text('# Target\n')
                    artifact.unlink()
                    artifact.symlink_to(target)
                current = {
                    'id': 'abc12345', 'provider': 'kimi_cli', 'sessionName': 'cao-bootstrap-discovery',
                    'session_incarnation_id': 'inc-1', 'status': 'completed',
                }
                working = str(root.resolve())
                if case == 'provider':
                    current['provider'] = 'codex'
                elif case == 'session':
                    current['sessionName'] = 'other-session'
                elif case == 'incarnation':
                    current['session_incarnation_id'] = ''
                elif case == 'processing':
                    current['status'] = 'processing'
                elif case == 'working-directory':
                    working = str(root.parent)
                options = {
                    'terminal_lister': lambda session: [{'id': 'abc12345'}],
                    'terminal_reader': lambda terminal: current,
                    'working_directory_reader': lambda terminal: {'working_directory': working},
                }
                with mock.patch.object(self.model, 'run_provider', side_effect=AssertionError('provider called')) as provider:
                    with self.assertRaises((self.model.BootstrapError, ValueError)):
                        self.model.generate_artifact(
                            root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                            'Do not resend', options, allow_late=True,
                        )
                provider.assert_not_called()
                self.assertEqual(self.model.load_state(root)['artifacts'], {})

    def test_late_artifact_does_not_replace_existing_hash(self):
        state = self.model.new_state('Post-it Wall', 'A local visual note wall')
        artifact = self.root / 'docs/product/vision.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_text('# Original\n')
        state['artifacts']['docs/product/vision.md'] = self.model.artifact_digest(artifact)
        artifact.write_text('# Changed\n')
        with mock.patch.object(self.model, 'run_provider') as provider:
            with self.assertRaises(self.model.BootstrapError):
                self.model.generate_artifact(
                    self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md',
                    'Do not resend', {}, allow_late=True,
                )
        provider.assert_not_called()

    def test_state_rejects_oversize_or_unknown_content_without_writing(self):
        for value in ('', 'x' * 101, None):
            with self.subTest(name=value):
                with self.assertRaises(self.model.BootstrapError):
                    self.model.new_state(value, 'description')
        with self.assertRaises(self.model.BootstrapError):
            self.model.new_state('Valid', 'x' * 4001)
        state = self.model.new_state('Valid', 'description')
        self.model.write_state(self.root, state)
        before = self.model.bootstrap_path(self.root).read_bytes()
        state['rawOutput'] = 'provider response'
        with self.assertRaises(self.model.BootstrapError):
            self.model.write_state(self.root, state)
        self.assertEqual(self.model.bootstrap_path(self.root).read_bytes(), before)

    def test_provider_mappings_and_arguments_are_fixed_and_safe(self):
        current = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'status': 'completed', 'worktree': '/workspace/.cao/test',
        }
        calls = []
        result = self.model.run_provider(
            self.root, 'discovery', 'test', '/workspace/.cao/test', 'bounded prompt',
            runner=lambda args: calls.append(args), terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=lambda terminal_id: dict(current),
            result_reader=lambda terminal_id: {'success': True, 'output': '{"status":"complete"}'},
        )
        self.assertEqual(result['terminalId'], 'abc12345')
        self.assertEqual(result['incarnation'], 'inc-1')
        arguments = calls[0]
        self.assertEqual(arguments[:2], ['cao', 'launch'])
        self.assertIn('developer', arguments)
        self.assertIn('kimi_cli', arguments)
        self.assertIn('--headless', arguments)
        self.assertIn('--async', arguments)
        self.assertIn('--auto-approve', arguments)
        self.assertNotIn('--yolo', arguments)
        self.assertLess(len(arguments[-1]), 16001)

    def test_resume_send_is_async_and_targets_the_exact_terminal(self):
        states = iter(['completed', 'processing', 'completed'])
        observed = []
        current = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'worktree': '/workspace',
        }
        calls = []
        def reader(terminal_id):
            status = next(states)
            observed.append(status)
            return dict(current, status=status)
        result = self.model.run_provider(
            self.root, 'synthesis', 'test', '/workspace', 'bounded prompt', resume=True,
            runner=lambda args: calls.append(args), terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=reader, poll_interval=0,
        )
        self.assertEqual(result['terminalId'], 'abc12345')
        self.assertEqual(observed, ['completed', 'processing', 'completed'])
        arguments = calls[0]
        self.assertEqual(arguments[:5], ['cao', 'session', 'send', 'cao-test', '--terminal'])
        self.assertEqual(arguments[5], 'abc12345')
        self.assertIn('--async', arguments)
        self.assertNotIn('--timeout', arguments)

    def test_resume_reconciles_processing_turn_without_resending(self):
        states = iter(['processing', 'completed'])
        current = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'worktree': '/workspace',
        }
        calls = []
        result = self.model.run_provider(
            self.root, 'synthesis', 'test', '/workspace', 'bounded prompt', resume=True,
            runner=lambda args: calls.append(args), terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=lambda terminal_id: dict(current, status=next(states)), poll_interval=0,
        )
        self.assertEqual(result['terminalId'], 'abc12345')
        self.assertEqual(calls, [])

    def test_resume_rejects_unchanged_completed_generation(self):
        current = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'worktree': '/workspace', 'status': 'completed',
            'status_generation': 7, 'output_generation': 4,
        }
        with self.assertRaises(self.model.BootstrapUncertain):
            self.model.run_provider(
                self.root, 'synthesis', 'test', '/workspace', 'bounded prompt', resume=True,
                runner=lambda args: None, terminal_lister=lambda session: [{'id': 'abc12345'}],
                terminal_reader=lambda terminal_id: current, poll_interval=0, maximum_polls=1,
            )

    def test_resume_validates_exact_identity_before_send(self):
        base = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli', 'worktree': '/workspace', 'status': 'completed',
            'output_generation': 4,
        }
        for field, value in (
            ('session_name', 'cao-other'), ('provider', 'codex'), ('worktree', '/other'),
            ('session_incarnation_id', ''),
        ):
            with self.subTest(field=field):
                calls = []
                generations = iter([4, 5])
                current = dict(base, **{field: value})
                def reader(terminal_id):
                    return dict(current, output_generation=next(generations))
                with self.assertRaises(self.model.BootstrapError):
                    self.model.run_provider(
                        self.root, 'synthesis', 'test', '/workspace', 'bounded prompt', resume=True,
                        runner=lambda args: calls.append(args), terminal_lister=lambda session: [{'id': 'abc12345'}],
                        terminal_reader=reader, poll_interval=0,
                    )
                self.assertEqual(calls, [])

    def test_container_failure_preserves_only_the_bounded_inner_diagnostic(self):
        failure = subprocess.CalledProcessError(
            1, ['docker'], stderr='untrusted container noise\nERROR: Provider reported a failed result\nSESSION=cao-bootstrap-synthesis\n',
        )
        with mock.patch.object(self.model.subprocess, 'run', side_effect=failure):
            with self.assertRaises(self.model.BootstrapError) as captured:
                self.model.compose_bootstrap(self.root, pathlib.PurePosixPath('/workspace'), ['resume'])
        self.assertEqual(str(captured.exception), 'Provider reported a failed result')
        self.assertNotIn('untrusted', str(captured.exception))

    def test_host_forwards_reconcile_through_fixed_compose_execution(self):
        completed = subprocess.CompletedProcess([], 0, stdout='{"status": "uncertain"}\n', stderr='')
        with mock.patch.object(self.model.subprocess, 'run', return_value=completed) as run:
            result = self.model.host_bootstrap(self.root, ['resume', '--reconcile'])
        self.assertEqual(result, {'status': 'uncertain'})
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ['docker', 'compose', '--project-name'])
        self.assertRegex(command[3], r'^aicouncil-[a-f0-9]{12}$')
        self.assertIn(
            'python3 tools/council_bootstrap.py --root /workspace resume --reconcile',
            command[-1],
        )
        self.assertNotIn('--yolo', command[-1])

    def test_container_uncertainty_preserves_status_and_exact_session(self):
        state = self.model.new_state('Uncertain Resume', 'Preserve exact recovery identity')
        state['sessions']['synthesis'] = 'cao-bootstrap-synthesis'
        self.model.write_state(self.root, state)
        failure = subprocess.CalledProcessError(
            1, ['docker'], stderr='ERROR: Provider launch outcome is uncertain\nSESSION=cao-bootstrap-synthesis\n',
        )
        errors = io.StringIO()
        with mock.patch.object(self.model.subprocess, 'run', side_effect=failure):
            with mock.patch.object(self.model.sys, 'stderr', errors):
                result = self.model.main(['--root', str(self.root), 'host', 'resume'])
        self.assertEqual(result, 1)
        self.assertEqual(self.model.load_state(self.root)['status'], 'uncertain')
        self.assertIn('SESSION=cao-bootstrap-synthesis', errors.getvalue())

    def test_provider_identity_failure_and_uncertain_launch_are_distinct(self):
        current = {
            'id': 'abc12345', 'session_name': 'other', 'session_incarnation_id': 'inc-1',
            'provider': 'codex', 'status': 'completed', 'worktree': '/other',
        }
        with self.assertRaises(self.model.BootstrapError):
            self.model.run_provider(
                self.root, 'codex', 'test', '/workspace/.cao/test', 'prompt',
                runner=lambda args: None, terminal_lister=lambda session: [{'id': 'abc12345'}],
                terminal_reader=lambda terminal_id: current,
                result_reader=lambda terminal_id: {'success': True, 'output': ''},
            )
        def failed(args):
            raise OSError('lost launch result')
        with self.assertRaises(self.model.BootstrapUncertain) as captured:
            self.model.run_provider(
                self.root, 'codex', 'test', '/workspace/.cao/test', 'prompt', runner=failed,
                terminal_lister=lambda session: [], terminal_reader=lambda terminal_id: current,
                result_reader=lambda terminal_id: {'success': False},
            )
        self.assertEqual(captured.exception.session, 'cao-test')

    def test_polling_waits_for_terminal_result_and_extracts_json(self):
        states = iter(['processing', 'completed'])
        current = {
            'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1',
            'provider': 'codex', 'worktree': '/workspace/.cao/test',
        }
        def reader(terminal_id):
            return dict(current, status=next(states))
        result = self.model.run_provider(
            self.root, 'codex', 'test', '/workspace/.cao/test', 'prompt',
            runner=lambda args: None, terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=reader,
            result_reader=lambda terminal_id: {'success': True, 'output': 'Result:\n{"status":"complete","findings":[]}'},
            poll_interval=0,
        )
        self.assertEqual(result['output'], 'Result:\n{"status":"complete","findings":[]}')
        payload = self.model.extract_json(result['output'])
        self.assertEqual(payload, {'status': 'complete', 'findings': []})
        with self.assertRaises(self.model.BootstrapError):
            self.model.extract_json('not json')


    def prepare_existing_review(self):
        docs = self.root / 'docs/architecture'
        docs.mkdir(parents=True)
        (self.root / 'docs/product').mkdir()
        (self.root / 'docs/product/vision.md').write_text('# Vision\n')
        (docs / 'blueprint.md').write_text('# Architecture\n')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'docs'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Architecture'], check=True)
        run_ids = {}
        for provider, terminal, path_name in (
            ('claude_code', 'abc12345', 'claude'), ('codex', 'def67890', 'codex'),
        ):
            worktree = self.root / '.cao/worktrees' / path_name
            subprocess.run(['git', '-C', str(self.root), 'worktree', 'add', '-q', '-b', f'review/{path_name}', str(worktree)], check=True)
            session = f'cao-{path_name}'
            incarnation = f'inc-{path_name}'
            run_id = council_runs.exact_run_id(session, incarnation)
            council_runs.write_record(self.root, {
                'schema': 1, 'runId': run_id, 'repository': str(self.root.resolve()),
                'issue': 'local/test#1', 'change': 'bootstrap-test', 'terminalId': terminal,
                'sessionName': session, 'incarnation': incarnation, 'role': 'reviewer',
                'provider': provider, 'model': 'unknown', 'worktree': str(worktree),
                'firstSeenAt': '2026-12-06T12:00:00Z', 'lastSeenAt': '2026-12-06T12:00:00Z',
            })
            run_ids[provider] = run_id
        review = council_review.start_review(self.root, 'docs/architecture/blueprint.md')
        for provider, finding_id in (('claude_code', 'claude-finding'), ('codex', 'codex-finding')):
            council_review.assign_reviewer(self.root, review['reviewId'], provider, run_ids[provider])
            path = self.root / f'.ai/council/runtime/review-input/{provider}.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({'status': 'complete', 'findings': [{
                'id': finding_id, 'severity': 'medium', 'evidence': 'Verified concern',
                'location': 'docs/architecture/blueprint.md:1',
            }]}))
            council_review.record_reviewer(self.root, review['reviewId'], provider, f'.ai/council/runtime/review-input/{provider}.json')
        return review

    def prepare_stale_synthesis(self):
        review = self.prepare_existing_review()
        state = self.model.new_state('Stale Synthesis', 'Recover a vanished provider session')
        state['stage'] = 'synthesis'
        state['status'] = 'uncertain'
        state['reviewId'] = review['reviewId']
        state['artifacts'][review['artifact']] = review['artifactHash']
        state['baseline'] = subprocess.check_output(
            ['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True,
        ).strip()
        state['sessions']['synthesis'] = 'cao-bootstrap-synthesis'
        self.model.write_state(self.root, state)
        return review

    def test_active_session_list_is_structured_validated_and_bounded(self):
        calls = []
        def runner(arguments):
            calls.append(arguments)
            return json.dumps([{
                'session': 'cao-bootstrap-synthesis', 'conductor': None, 'terminal_count': 0,
            }])
        lister = getattr(self.model, 'list_active_sessions', None)
        self.assertIsNotNone(lister)
        self.assertEqual(lister(runner), {'cao-bootstrap-synthesis'})
        self.assertEqual(calls, [['cao', 'session', 'list', '--json']])
        invalid = [
            'not json', '{}', '[{}]',
            json.dumps([{'session': 'Not Valid', 'conductor': None, 'terminal_count': 0}]),
            json.dumps([{'session': f'cao-{index}', 'conductor': None, 'terminal_count': 0} for index in range(201)]),
        ]
        for payload in invalid:
            with self.subTest(payload=payload[:80]):
                with self.assertRaises(self.model.BootstrapError):
                    lister(lambda arguments: payload)
        with self.assertRaises(self.model.BootstrapError):
            lister(lambda arguments: (_ for _ in ()).throw(OSError('unavailable')))

    def test_reconcile_refuses_live_invalid_or_already_written_synthesis(self):
        review = self.prepare_stale_synthesis()
        calls = []
        def assert_refused(active_sessions):
            with self.assertRaises(self.model.BootstrapError):
                try:
                    self.model.complete_synthesis(
                        self.root, review['reviewId'], runner=lambda arguments: calls.append(arguments),
                        reconcile=True, active_session_lister=lambda: active_sessions,
                        recovery_session='bootstrap-synthesis-recovery-test',
                    )
                except TypeError as error:
                    self.fail(f'reconciliation interface is missing: {error}')
        assert_refused({'cao-bootstrap-synthesis'})
        self.assertEqual(calls, [])
        state = self.model.load_state(self.root)
        state['status'] = 'running'
        self.model.write_state(self.root, state)
        assert_refused(set())
        self.assertEqual(calls, [])
        state['status'] = 'uncertain'
        self.model.write_state(self.root, state)
        output = self.root / '.ai/council/runtime/review-input/synthesis.json'
        output.write_text('{}\n')
        assert_refused(set())
        self.assertEqual(calls, [])
        self.assertEqual(output.read_text(), '{}\n')

    def test_run_inception_reconcile_never_falls_through_for_ineligible_reviews(self):
        review = self.prepare_stale_synthesis()
        current = council_review.load_review(self.root, review['reviewId'])
        resolved = json.loads(json.dumps(current))
        resolved['resolution'] = {'decision': 'changes-required'}
        incomplete = json.loads(json.dumps(current))
        incomplete['reviewers'][0]['status'] = 'pending'
        for label, variant in (('resolved', resolved), ('incomplete', incomplete)):
            with self.subTest(review=label):
                before = self.model.bootstrap_path(self.root).read_bytes()
                calls = []
                with mock.patch.object(self.model, 'load_review', return_value=variant), \
                        mock.patch.object(self.model, 'generate_artifact', side_effect=AssertionError('provider fallthrough')):
                    try:
                        self.model.run_inception(
                            self.root, runner=lambda arguments: calls.append(arguments), reconcile=True,
                        )
                    except self.model.BootstrapError:
                        pass
                    except AssertionError as error:
                        self.fail(str(error))
                    except TypeError as error:
                        self.fail(f'reconciliation interface is missing: {error}')
                self.assertEqual(calls, [])
                self.assertEqual(self.model.bootstrap_path(self.root).read_bytes(), before)

    def test_run_inception_reconcile_fails_closed_when_active_sessions_are_unknown(self):
        review = self.prepare_stale_synthesis()
        calls = []
        def runner(arguments):
            calls.append(arguments)
            return 'not json'
        with self.assertRaises(self.model.BootstrapError):
            self.model.run_inception(self.root, runner=runner, reconcile=True)
        self.assertEqual(calls, [['cao', 'session', 'list', '--json']])

    def test_reconcile_launches_one_replacement_and_preserves_review_evidence(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        review = self.prepare_stale_synthesis()
        review_path = self.root / '.ai/council/runtime/reviews' / f"{review['reviewId']}.json"
        reviewers_before = council_review.load_review(self.root, review['reviewId'])['reviewers']
        run_paths = sorted((self.root / '.ai/council/runtime/runs').glob('*.json'))
        runs_before = {path.name: path.read_bytes() for path in run_paths}
        calls = []
        recovery_session = 'bootstrap-synthesis-recovery-test'
        expected_session = f'cao-{recovery_session}'
        worktree = self.root / '.cao/worktrees/synthesis'
        current = {
            'id': 'cafe1234', 'session_name': expected_session,
            'session_incarnation_id': 'inc-recovery', 'provider': 'kimi_cli',
            'status': 'completed', 'worktree': str(worktree),
        }
        def runner(arguments):
            calls.append(arguments)
            state = self.model.load_state(self.root)
            self.assertEqual(state['sessions']['synthesis'], expected_session)
            path = self.root / '.ai/council/runtime/review-input/synthesis.json'
            path.write_text(json.dumps({
                'status': 'complete', 'agreement': [
                    {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                    {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
                ], 'disagreement': [], 'unresolved': [],
            }))
        try:
            state = self.model.complete_synthesis(
                self.root, review['reviewId'], runner=runner,
                terminal_lister=lambda session: [{'id': 'cafe1234'}] if session == expected_session else [],
                terminal_reader=lambda terminal_id: current,
                result_reader=lambda terminal_id: {'success': True, 'output': ''},
                reconcile=True, active_session_lister=lambda: set(), recovery_session=recovery_session,
            )
        except TypeError as error:
            self.fail(f'reconciliation interface is missing: {error}')
        self.assertEqual(state['stage'], 'awaiting-approval')
        self.assertEqual(state['status'], 'waiting-approval')
        self.assertEqual(state['sessions']['synthesis'], expected_session)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ['cao', 'launch'])
        self.assertEqual(calls[0][calls[0].index('--session-name') + 1], recovery_session)
        self.assertNotIn('--yolo', calls[0])
        stored = council_review.load_review(self.root, review['reviewId'])
        self.assertEqual(stored['reviewers'], reviewers_before)
        self.assertEqual(stored['synthesis']['status'], 'complete')
        for name, content in runs_before.items():
            self.assertEqual((self.root / '.ai/council/runtime/runs' / name).read_bytes(), content)
        self.model.complete_synthesis(
            self.root, review['reviewId'], runner=runner, reconcile=True,
            active_session_lister=lambda: self.fail('completed synthesis must not inspect sessions'),
        )
        self.assertEqual(len(calls), 1)

    def test_uncertain_replacement_launch_reuses_the_persisted_new_session(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        review = self.prepare_stale_synthesis()
        recovery_session = 'bootstrap-synthesis-recovery-test'
        expected_session = f'cao-{recovery_session}'
        with self.assertRaises(self.model.BootstrapUncertain) as captured:
            try:
                self.model.complete_synthesis(
                    self.root, review['reviewId'], runner=lambda arguments: (_ for _ in ()).throw(OSError('lost launch')),
                    reconcile=True, active_session_lister=lambda: set(), recovery_session=recovery_session,
                )
            except TypeError as error:
                self.fail(f'reconciliation interface is missing: {error}')
        self.assertEqual(captured.exception.session, expected_session)
        state = self.model.load_state(self.root)
        self.assertEqual(state['sessions']['synthesis'], expected_session)
        state['status'] = 'uncertain'
        self.model.write_state(self.root, state)
        worktree = self.root / '.cao/worktrees/synthesis'
        states = iter(['completed', 'processing', 'completed'])
        current = {
            'id': 'cafe1234', 'session_name': expected_session,
            'session_incarnation_id': 'inc-recovery', 'provider': 'kimi_cli',
            'worktree': str(worktree), 'output_generation': 4,
        }
        calls = []
        def runner(arguments):
            calls.append(arguments)
            (self.root / '.ai/council/runtime/review-input/synthesis.json').write_text(json.dumps({
                'status': 'complete', 'agreement': [
                    {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                    {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
                ], 'disagreement': [], 'unresolved': [],
            }))
        state = self.model.complete_synthesis(
            self.root, review['reviewId'], runner=runner,
            terminal_lister=lambda session: [{'id': 'cafe1234'}],
            terminal_reader=lambda terminal_id: dict(current, status=next(states), output_generation=5),
            result_reader=lambda terminal_id: {'success': True, 'output': ''},
        )
        self.assertEqual(state['status'], 'waiting-approval')
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:5], ['cao', 'session', 'send', expected_session, '--terminal'])
        self.assertEqual(state['sessions']['synthesis'], expected_session)

    def test_late_synthesis_rejects_changed_original_incarnation_without_resending(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        review = self.prepare_stale_synthesis()
        session = 'cao-bootstrap-synthesis-recovery-test'
        worktree = self.root / '.cao/worktrees/synthesis'
        state = self.model.load_state(self.root)
        state['sessions']['synthesis'] = session
        state['status'] = 'failed'
        state['error'] = 'Provider returned no valid JSON object'
        state['providerRuns']['synthesis'] = {
            'terminalId': 'cafe1234', 'session': session, 'incarnation': 'inc-original',
            'provider': 'kimi_cli', 'worktree': str(worktree.resolve()),
        }
        self.model.write_state(self.root, state)
        output = self.root / '.ai/council/runtime/review-input/synthesis.json'
        output.write_text(json.dumps({
            'status': 'complete', 'agreement': [
                {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
            ], 'disagreement': [], 'unresolved': [],
        }))
        current = {
            'id': 'cafe1234', 'session_name': session, 'session_incarnation_id': 'inc-replacement',
            'provider': 'kimi_cli', 'status': 'completed',
        }
        with mock.patch.object(self.model, 'run_provider') as provider:
            with self.assertRaises(self.model.BootstrapError):
                self.model.complete_synthesis(
                    self.root, review['reviewId'], terminal_lister=lambda name: [{'id': 'cafe1234'}],
                    terminal_reader=lambda terminal_id: current,
                    working_directory_reader=lambda terminal_id: {'working_directory': str(worktree.resolve())},
                )
        provider.assert_not_called()
        self.assertFalse(council_review.load_review(self.root, review['reviewId'])['synthesis']['runId'])

    def test_late_synthesis_does_not_replace_adopted_hash_when_file_changes(self):
        review = self.prepare_stale_synthesis()
        session = 'cao-bootstrap-synthesis-recovery-test'
        worktree = self.root / '.cao/worktrees/synthesis'
        state = self.model.load_state(self.root)
        state['sessions']['synthesis'] = session
        state['status'] = 'failed'
        state['providerRuns']['synthesis'] = {
            'terminalId': 'cafe1234', 'session': session, 'incarnation': 'inc-recovery',
            'provider': 'kimi_cli', 'worktree': str(worktree.resolve()),
        }
        self.model.write_state(self.root, state)
        output = self.root / '.ai/council/runtime/review-input/synthesis.json'
        output.write_text(json.dumps({
            'status': 'complete', 'agreement': [
                {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
            ], 'disagreement': [], 'unresolved': [],
        }))
        original_digest = self.model.artifact_digest(output)
        current = {
            'id': 'cafe1234', 'session_name': session, 'session_incarnation_id': 'inc-recovery',
            'provider': 'kimi_cli', 'status': 'completed',
        }
        def change_output(*args, **kwargs):
            output.write_text('changed after adoption')
            return {'runId': 'c' * 64}
        with mock.patch.object(self.model, 'link_run', side_effect=change_output), \
                mock.patch.object(self.model, 'run_provider') as provider:
            with self.assertRaises((self.model.BootstrapError, council_review.ReviewError)):
                self.model.complete_synthesis(
                    self.root, review['reviewId'], terminal_lister=lambda name: [{'id': 'cafe1234'}],
                    terminal_reader=lambda terminal_id: current,
                    working_directory_reader=lambda terminal_id: {'working_directory': str(worktree.resolve())},
                )
        provider.assert_not_called()
        recovered = self.model.load_state(self.root)
        self.assertEqual(recovered['artifacts']['.ai/council/runtime/review-input/synthesis.json'], original_digest)

    def test_late_recovery_output_is_recorded_without_resending_the_prompt(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        review = self.prepare_stale_synthesis()
        session = 'cao-bootstrap-synthesis-recovery-test'
        state = self.model.load_state(self.root)
        state['sessions']['synthesis'] = session
        state['status'] = 'failed'
        state['error'] = 'Provider returned no valid JSON object'
        state['providerRuns']['synthesis'] = {
            'terminalId': 'cafe1234', 'session': session, 'incarnation': 'inc-recovery',
            'provider': 'kimi_cli', 'worktree': str((self.root / '.cao/worktrees/synthesis').resolve()),
        }
        self.model.write_state(self.root, state)
        output = self.root / '.ai/council/runtime/review-input/synthesis.json'
        output.write_text(json.dumps({
            'status': 'complete', 'agreement': [
                {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
            ], 'disagreement': [], 'unresolved': [],
        }))
        before = output.read_bytes()
        worktree = self.root / '.cao/worktrees/synthesis'
        current = {
            'id': 'cafe1234', 'session_name': session,
            'session_incarnation_id': 'inc-recovery', 'provider': 'kimi_cli',
            'status': 'completed',
        }
        calls = []
        try:
            state = self.model.complete_synthesis(
                self.root, review['reviewId'],
                runner=lambda arguments: (_ for _ in ()).throw(OSError('must not resend')),
                terminal_lister=lambda name: [{'id': 'cafe1234'}],
                terminal_reader=lambda terminal_id: current,
                working_directory_reader=lambda terminal_id: {'working_directory': str(worktree.resolve())},
            )
        except self.model.BootstrapUncertain:
            self.fail('late output was not adopted from the exact completed recovery session')
        self.assertEqual(state['status'], 'waiting-approval')
        self.assertEqual(calls, [])
        self.assertEqual(output.read_bytes(), before)
        stored = council_review.load_review(self.root, review['reviewId'])
        self.assertEqual(stored['synthesis']['status'], 'complete')

    def test_existing_awaiting_synthesis_is_completed_automatically_and_not_repeated(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        review = self.prepare_existing_review()
        calls = []
        observed_stages = []
        synthesis_worktree = self.root / '.cao/worktrees/synthesis'
        current = {
            'id': 'cafe1234', 'session_name': 'cao-test-synthesis',
            'session_incarnation_id': 'inc-synthesis', 'provider': 'kimi_cli',
            'status': 'completed', 'worktree': str(synthesis_worktree),
        }
        def runner(arguments):
            calls.append(arguments)
            current_state = self.model.load_state(self.root)
            observed_stages.append((current_state['stage'], current_state['status']))
            path = self.root / '.ai/council/runtime/review-input/synthesis.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                'status': 'complete', 'agreement': [
                    {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                    {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
                ], 'disagreement': [], 'unresolved': [],
            }))
        state = self.model.complete_synthesis(
            self.root, review['reviewId'], runner=runner,
            terminal_lister=lambda session: [{'id': 'cafe1234'}], terminal_reader=lambda terminal_id: current,
            result_reader=lambda terminal_id: {'success': True, 'output': ''}, session='test-synthesis',
        )
        self.assertEqual(state['stage'], 'awaiting-approval')
        self.assertEqual(state['status'], 'waiting-approval')
        self.assertEqual(state['reviewId'], review['reviewId'])
        self.assertEqual(observed_stages, [('synthesis', 'running')])
        self.assertEqual(len(calls), 1)
        stored = council_review.load_review(self.root, review['reviewId'])
        self.assertEqual(stored['synthesis']['status'], 'complete')
        repeated = self.model.complete_synthesis(
            self.root, review['reviewId'], runner=runner,
            terminal_lister=lambda session: [{'id': 'cafe1234'}], terminal_reader=lambda terminal_id: current,
            result_reader=lambda terminal_id: {'success': True, 'output': ''}, session='test-synthesis',
        )
        self.assertEqual(repeated['status'], 'waiting-approval')
        self.assertEqual(len(calls), 1)

    def test_fake_provider_inception_runs_end_to_end_and_resume_skips_completed_stages(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        (self.root / 'README.md').write_text('Test\n')
        subprocess.run(['git', 'init', '-q', '-b', 'bootstrap/test', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        sessions = {
            'cao-bootstrap-discovery': ('aaaa0001', 'kimi_cli'),
            'cao-bootstrap-architecture': ('aaaa0002', 'kimi_cli'),
            'cao-bootstrap-claude': ('abc12345', 'claude_code'),
            'cao-bootstrap-codex': ('def67890', 'codex'),
            'cao-bootstrap-synthesis': ('cafe1234', 'kimi_cli'),
            'cao-bootstrap-planning': ('aaaa0003', 'kimi_cli'),
        }
        calls = []
        review_barrier = threading.Barrier(2)
        def runner(arguments):
            session = arguments[arguments.index('--session-name') + 1]
            calls.append(session)
            if session in ('bootstrap-claude', 'bootstrap-codex'):
                review_barrier.wait(timeout=2)
            if session == 'bootstrap-discovery':
                path = self.root / 'docs/product/vision.md'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# Vision\n\nSmall local notes.\n')
            elif session == 'bootstrap-architecture':
                path = self.root / 'docs/architecture/blueprint.md'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# Architecture\n\nStatic browser application.\n')
            elif session == 'bootstrap-synthesis':
                path = self.root / '.ai/council/runtime/review-input/synthesis.json'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({'status': 'complete', 'agreement': [
                    {'summary': 'Claude concern', 'references': [{'provider': 'claude_code', 'findingId': 'claude-finding'}]},
                    {'summary': 'Codex concern', 'references': [{'provider': 'codex', 'findingId': 'codex-finding'}]},
                ], 'disagreement': [], 'unresolved': []}))
            elif session == 'bootstrap-planning':
                path = self.root / '.ai/council/runtime/bootstrap-plan.json'
                path.write_text(json.dumps({
                    'milestones': [{'key': 'RELEASE-001', 'title': 'MVP', 'description': 'First slice', 'dueOn': '', 'state': 'open'}],
                    'items': [
                        {'key': 'EPIC-001', 'title': 'Application', 'description': 'Product epic', 'kind': 'epic', 'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': 'RELEASE-001'},
                        {'key': 'FEAT-001', 'title': 'Walking skeleton', 'description': 'First usable flow', 'kind': 'feature', 'priority': 'high', 'parent': 'EPIC-001', 'dependsOn': ['EPIC-001'], 'milestone': 'RELEASE-001'},
                    ],
                }))
        def lister(session):
            return [{'id': sessions[session][0]}]
        def reader(terminal_id):
            session = next(name for name, values in sessions.items() if values[0] == terminal_id)
            provider = sessions[session][1]
            if terminal_id == 'abc12345': worktree = self.root / '.cao/worktrees/claude'
            elif terminal_id == 'def67890': worktree = self.root / '.cao/worktrees/codex'
            elif terminal_id == 'cafe1234': worktree = self.root / '.cao/worktrees/synthesis'
            else: worktree = self.root
            return {'id': terminal_id, 'session_name': session, 'session_incarnation_id': f'inc-{terminal_id}', 'provider': provider, 'worktree': str(worktree.resolve()), 'status': 'completed'}
        def results(terminal_id):
            if terminal_id == 'abc12345':
                payload = {'status': 'complete', 'findings': [{'id': 'claude-finding', 'severity': 'medium', 'evidence': 'Claude evidence', 'location': 'docs/architecture/blueprint.md:1'}]}
            elif terminal_id == 'def67890':
                payload = {'status': 'complete', 'findings': [{'id': 'codex-finding', 'severity': 'low', 'evidence': 'Codex evidence', 'location': 'docs/architecture/blueprint.md:1'}]}
            else:
                payload = {'status': 'complete'}
            return {'success': True, 'output': json.dumps(payload)}
        state = self.model.run_inception(
            self.root, 'Test App', 'Small test application', runner=runner,
            terminal_lister=lister, terminal_reader=reader, result_reader=results,
        )
        self.assertEqual(state['stage'], 'awaiting-approval')
        self.assertEqual(len(calls), 5)
        review = council_review.load_review(self.root, state['reviewId'])
        self.assertEqual(review['synthesis']['status'], 'complete')
        self.assertTrue(all(item['status'] == 'complete' for item in review['reviewers']))
        self.assertNotEqual(review['reviewers'][0]['runId'], review['reviewers'][1]['runId'])
        self.assertTrue((self.root / 'docs/product/vision.md').is_file())
        self.assertTrue((self.root / 'docs/architecture/blueprint.md').is_file())
        repeated = self.model.run_inception(
            self.root, 'Test App', 'Small test application', runner=runner,
            terminal_lister=lister, terminal_reader=reader, result_reader=results,
        )
        self.assertEqual(repeated['status'], 'waiting-approval')
        self.assertEqual(len(calls), 5)
        with self.assertRaises(ValueError):
            self.model.approve_architecture(self.root, state['reviewId'], 'kimi', 'Provider self approval')
        approved = self.model.approve_architecture(self.root, state['reviewId'], 'human-owner', 'Reviewed findings and accept the architecture', approve_vision=True)
        self.assertEqual(approved['stage'], 'planning')
        completed = self.model.generate_plan(
            self.root, runner=runner, terminal_lister=lister, terminal_reader=reader,
            result_reader=results, openspec_validator=lambda change: None,
        )
        self.assertEqual(completed['stage'], 'complete')
        from tools import council_planning
        plan = council_planning.load_plan(self.root)
        self.assertEqual(len(plan['items']), 2)
        self.assertEqual(len(plan['milestones']), 1)
        self.assertEqual(plan['approvalStatus'], 'not-approved')
        self.assertTrue((self.root / 'openspec/changes/bootstrap-test-app/proposal.md').is_file())
        self.assertEqual(len(calls), 6)

    def test_invalid_generated_plan_preserves_existing_plan_bytes(self):
        state = self.model.new_state('Invalid Plan', 'Test invalid generation')
        docs = self.root / 'docs/architecture'
        docs.mkdir(parents=True)
        (docs / 'blueprint.md').write_text('# Blueprint\n')
        review = council_review.start_review(self.root, 'docs/architecture/blueprint.md')
        review['synthesis']['status'] = 'complete'
        review['synthesis']['runId'] = 'a' * 64
        review['resolution'] = {'approver': 'human', 'decision': 'approved', 'rationale': 'Accepted', 'resolvedAt': '2026-12-06T12:00:00Z'}
        council_review.write_review(self.root, review)
        state['reviewId'] = review['reviewId']
        state['stage'] = 'planning'
        state['status'] = 'ready'
        self.model.write_state(self.root, state)
        from tools import council_planning
        original = council_planning.load_plan(self.root)
        def runner(arguments):
            path = self.root / '.ai/council/runtime/bootstrap-plan.json'
            path.write_text(json.dumps({'milestones': [], 'items': [{
                'key': 'FEAT-001', 'title': 'Invalid', 'description': '', 'kind': 'feature',
                'priority': 'high', 'parent': '', 'dependsOn': ['MISSING-001'], 'milestone': '',
            }]}))
        current = {'id': 'aaaa0003', 'session_name': 'cao-bootstrap-planning', 'session_incarnation_id': 'inc-plan', 'provider': 'kimi_cli', 'worktree': str(self.root.resolve()), 'status': 'completed'}
        with self.assertRaises(ValueError):
            self.model.generate_plan(
                self.root, runner=runner, terminal_lister=lambda session: [{'id': 'aaaa0003'}],
                terminal_reader=lambda terminal_id: current,
                result_reader=lambda terminal_id: {'success': True, 'output': ''},
            )
        self.assertEqual(council_planning.load_plan(self.root)['items'], original['items'])
        self.assertFalse(council_planning.planning_path(self.root).exists())

    def test_late_planning_output_uses_exact_original_identity_without_redispatch(self):
        for case in ('adopted', 'changed-incarnation'):
            with self.subTest(case=case):
                root = self.root / case
                root.mkdir()
                docs = root / 'docs/architecture'
                docs.mkdir(parents=True)
                (docs / 'blueprint.md').write_text('# Blueprint\n')
                review = council_review.start_review(root, 'docs/architecture/blueprint.md')
                review['synthesis']['status'] = 'complete'
                review['synthesis']['runId'] = 'a' * 64
                review['resolution'] = {'approver': 'human', 'decision': 'approved', 'rationale': 'Accepted', 'resolvedAt': '2026-12-06T12:00:00Z'}
                council_review.write_review(root, review)
                state = self.model.new_state('Late Plan', 'Recover exact planning output')
                state['reviewId'] = review['reviewId']
                state['stage'] = 'planning'
                state['status'] = 'failed'
                state['sessions']['planning'] = 'cao-bootstrap-planning'
                state['providerRuns']['planning'] = {
                    'terminalId': 'aaaa0003', 'session': 'cao-bootstrap-planning', 'incarnation': 'inc-plan',
                    'provider': 'kimi_cli', 'worktree': str(root.resolve()),
                }
                self.model.write_state(root, state)
                output = root / '.ai/council/runtime/bootstrap-plan.json'
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'milestones': [], 'items': [{
                    'key': 'EPIC-001', 'title': 'Epic', 'description': 'Scope', 'kind': 'epic',
                    'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': '',
                }]}))
                current = {
                    'id': 'aaaa0003', 'session_name': 'cao-bootstrap-planning',
                    'session_incarnation_id': 'inc-other' if case == 'changed-incarnation' else 'inc-plan',
                    'provider': 'kimi_cli', 'worktree': str(root.resolve()), 'status': 'completed',
                }
                with mock.patch.object(self.model, 'run_provider') as provider, mock.patch.object(self.model, 'set_workflow_stage'):
                    if case == 'changed-incarnation':
                        with self.assertRaises(self.model.BootstrapError):
                            self.model.generate_plan(
                                root, terminal_lister=lambda session: [{'id': 'aaaa0003'}], terminal_reader=lambda terminal_id: current,
                                working_directory_reader=lambda terminal_id: {'working_directory': str(root.resolve())},
                                openspec_validator=lambda change: None,
                            )
                    else:
                        completed = self.model.generate_plan(
                            root, terminal_lister=lambda session: [{'id': 'aaaa0003'}], terminal_reader=lambda terminal_id: current,
                            working_directory_reader=lambda terminal_id: {'working_directory': str(root.resolve())},
                            openspec_validator=lambda change: None,
                        )
                        self.assertEqual(completed['status'], 'complete')
                provider.assert_not_called()

    def test_main_status_is_read_only_and_hides_description(self):
        state = self.model.new_state('Status App', 'Private product details')
        self.model.write_state(self.root, state)
        before = self.model.bootstrap_path(self.root).read_bytes()
        output = io.StringIO()
        with mock.patch.object(self.model.sys, 'stdout', output):
            result = self.model.main(['--root', str(self.root), 'status'])
        self.assertEqual(result, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload['name'], 'Status App')
        self.assertNotIn('description', payload)
        self.assertEqual(self.model.bootstrap_path(self.root).read_bytes(), before)

    def test_existing_artifacts_and_corrupt_state_fail_closed_without_provider_calls(self):
        state = self.model.new_state('Preserve', 'Existing work must survive')
        self.model.write_state(self.root, state)
        vision = self.root / 'docs/product/vision.md'
        vision.parent.mkdir(parents=True)
        vision.write_text('Human authored vision\n')
        calls = []
        with self.assertRaises(self.model.BootstrapError):
            self.model.generate_artifact(
                self.root, state, 'discovery', 'bootstrap-discovery', 'docs/product/vision.md', 'prompt',
                {'runner': lambda args: calls.append(args), 'terminal_lister': lambda session: [], 'terminal_reader': lambda terminal_id: {}},
            )
        self.assertEqual(vision.read_text(), 'Human authored vision\n')
        self.assertEqual(calls, [])
        path = self.model.bootstrap_path(self.root)
        path.write_text('{malformed')
        before = path.read_bytes()
        with self.assertRaises(self.model.BootstrapError):
            self.model.run_inception(self.root, 'Preserve', 'Existing work must survive')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(calls, [])

    def test_review_worktree_must_match_branch_and_baseline(self):
        (self.root / 'README.md').write_text('Test\n')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        baseline = subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip()
        path = self.root / '.cao/worktrees/claude'
        subprocess.run(['git', '-C', str(self.root), 'worktree', 'add', '-q', '-b', 'wrong/branch', str(path), baseline], check=True)
        with self.assertRaises(self.model.BootstrapError):
            self.model.ensure_review_worktree(self.root, 'claude', baseline)
        self.assertEqual(subprocess.check_output(['git', '-C', str(path), 'branch', '--show-current'], text=True).strip(), 'wrong/branch')

    def test_existing_openspec_content_is_not_overwritten(self):
        state = self.model.new_state('OpenSpec App', 'Preserve authored planning')
        change = self.root / 'openspec/changes/bootstrap-openspec-app'
        change.mkdir(parents=True)
        (change / 'proposal.md').write_text('Human proposal\n')
        payload = {'milestones': [], 'items': [{
            'key': 'EPIC-001', 'title': 'Epic', 'description': 'Scope', 'kind': 'epic',
            'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': '',
        }]}
        with self.assertRaises(self.model.BootstrapError):
            self.model.write_openspec_artifacts(self.root, state, payload)
        self.assertEqual((change / 'proposal.md').read_text(), 'Human proposal\n')

    def test_lost_structured_result_is_uncertain_with_exact_session(self):
        current = {'id': 'abc12345', 'session_name': 'cao-test', 'session_incarnation_id': 'inc-1', 'provider': 'codex', 'worktree': '/workspace/.cao/test', 'status': 'completed'}
        def lost(terminal_id):
            raise self.model.BootstrapError('lost provider output')
        with self.assertRaises(self.model.BootstrapUncertain) as captured:
            self.model.run_provider(
                self.root, 'codex', 'test', '/workspace/.cao/test', 'prompt',
                runner=lambda args: None, terminal_lister=lambda session: [{'id': 'abc12345'}],
                terminal_reader=lambda terminal_id: current, result_reader=lost,
            )
        self.assertEqual(captured.exception.session, 'cao-test')

    def test_existing_plan_resume_refuses_before_provider_launch(self):
        state = self.model.new_state('Existing Plan', 'Do not duplicate planning')
        docs = self.root / 'docs/architecture'
        docs.mkdir(parents=True)
        (docs / 'blueprint.md').write_text('# Blueprint\n')
        review = council_review.start_review(self.root, 'docs/architecture/blueprint.md')
        review['synthesis']['status'] = 'complete'
        review['synthesis']['runId'] = 'a' * 64
        review['resolution'] = {'approver': 'human', 'decision': 'approved', 'rationale': 'Accepted', 'resolvedAt': '2026-12-06T12:00:00Z'}
        council_review.write_review(self.root, review)
        state['reviewId'] = review['reviewId']
        state['stage'] = 'planning'
        self.model.write_state(self.root, state)
        from tools import council_planning
        plan = council_planning.create_item(self.root, {
            'key': 'EPIC-001', 'title': 'Existing', 'description': '', 'kind': 'epic',
            'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': '',
        }, council_planning.load_plan(self.root)['revision'])
        before = council_planning.planning_path(self.root).read_bytes()
        calls = []
        with self.assertRaises(self.model.BootstrapError):
            self.model.generate_plan(self.root, runner=lambda args: calls.append(args), openspec_validator=lambda change: None)
        self.assertEqual(calls, [])
        self.assertEqual(council_planning.planning_path(self.root).read_bytes(), before)

    def test_resume_with_unrelated_staged_file_preserves_index_and_head(self):
        (self.root / 'README.md').write_text('Test\n')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        artifacts = {
            'docs/product/vision.md': '# Vision\n',
            'docs/architecture/blueprint.md': '# Architecture\n',
        }
        state = self.model.new_state('Preserve Index', 'Keep unrelated staged work')
        state['stage'] = 'architecture'
        for relative, content in artifacts.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            state['artifacts'][relative] = self.model.artifact_digest(path)
        self.model.write_state(self.root, state)
        (self.root / 'notes.txt').write_text('Human staged work\n')
        subprocess.run(['git', '-C', str(self.root), 'add', 'notes.txt'], check=True)
        head = subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip()
        staged = subprocess.check_output(['git', '-C', str(self.root), 'diff', '--cached', '--name-only'], text=True).splitlines()
        with mock.patch.object(self.model, 'ensure_review_worktree', side_effect=self.model.BootstrapError('stop after baseline')):
            with self.assertRaises(self.model.BootstrapError):
                self.model.run_inception(self.root)
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip(), head)
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.root), 'diff', '--cached', '--name-only'], text=True).splitlines(), staged)
        self.assertEqual((self.root / 'notes.txt').read_text(), 'Human staged work\n')

    def test_malformed_reviewer_does_not_block_valid_result_or_resume_it(self):
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        (self.root / 'README.md').write_text('Test\n')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Initial'], check=True)
        artifacts = {
            'docs/product/vision.md': '# Vision\n',
            'docs/architecture/blueprint.md': '# Architecture\n',
        }
        state = self.model.new_state('Reviewer Recovery', 'Preserve independent valid evidence')
        state['stage'] = 'architecture'
        for relative, content in artifacts.items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            state['artifacts'][relative] = self.model.artifact_digest(path)
        self.model.write_state(self.root, state)
        sessions = {'cao-bootstrap-claude': 'abc12345', 'cao-bootstrap-codex': 'def67890'}
        claude_read = threading.Event()
        claude_valid = False
        resume_reads = 0
        calls = []
        def runner(arguments):
            session = arguments[arguments.index('--session-name') + 1] if '--session-name' in arguments else arguments[3]
            calls.append(session)
        def lister(session):
            return [{'id': sessions[session]}]
        def reader(terminal_id):
            nonlocal resume_reads
            role = 'claude' if terminal_id == 'abc12345' else 'codex'
            if role == 'codex':
                self.assertTrue(claude_read.wait(timeout=2))
            else:
                claude_read.set()
            status = 'completed'
            if role == 'claude' and claude_valid:
                resume_reads += 1
                if resume_reads == 2:
                    status = 'processing'
            return {
                'id': terminal_id, 'session_name': f'cao-bootstrap-{role}',
                'session_incarnation_id': f'inc-{role}',
                'provider': 'claude_code' if role == 'claude' else 'codex',
                'worktree': str((self.root / '.cao/worktrees' / role).resolve()), 'status': status,
            }
        def results(terminal_id):
            role = 'claude' if terminal_id == 'abc12345' else 'codex'
            if role == 'claude' and not claude_valid:
                return {'success': True, 'output': 'not json'}
            return {'success': True, 'output': json.dumps({'status': 'complete', 'findings': [{
                'id': f'{role}-finding', 'severity': 'medium', 'evidence': f'{role} evidence',
                'location': 'docs/architecture/blueprint.md:1',
            }]})}
        options = {'runner': runner, 'terminal_lister': lister, 'terminal_reader': reader, 'result_reader': results}
        with self.assertRaises(self.model.BootstrapError):
            self.model.run_inception(self.root, **options)
        state = self.model.load_state(self.root)
        review = council_review.load_review(self.root, state['reviewId'])
        claude = next(item for item in review['reviewers'] if item['provider'] == 'claude_code')
        codex = next(item for item in review['reviewers'] if item['provider'] == 'codex')
        self.assertNotEqual(claude['status'], 'complete')
        self.assertEqual(codex['status'], 'complete')
        self.assertIn('codex', state['runs'])
        claude_valid = True
        calls.clear()
        with mock.patch.object(self.model, 'complete_synthesis', return_value={'stage': 'awaiting-approval'}) as synthesis:
            self.model.run_inception(self.root, **options)
        self.assertEqual(calls, ['cao-bootstrap-claude'])
        synthesis.assert_called_once()
        review = council_review.load_review(self.root, state['reviewId'])
        self.assertTrue(all(item['status'] == 'complete' for item in review['reviewers']))


if __name__ == '__main__':
    unittest.main()
