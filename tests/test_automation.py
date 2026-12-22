import concurrent.futures
import copy
import datetime
import importlib
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from tools import council_planning, council_publish, council_runs


NOW = datetime.datetime(2026, 12, 6, 12, 0, tzinfo=datetime.timezone.utc)


def delivery_config():
    return {
        'version': 1, 'repository': 'owner/name',
        'project': {'ownerType': 'user', 'owner': 'login', 'number': 21, 'id': 'PVT_test'},
        'fields': {
            'status': {'id': 'PVTSSF_test', 'categories': {
                'todo': ['opt-t'], 'inProgress': ['opt-i'], 'review': [], 'blocked': [], 'done': ['opt-d'],
            }},
            'iteration': None, 'priority': None, 'estimate': None,
        },
        'selectedIterationId': None,
        'eligibility': {'includePullRequests': False, 'includeDrafts': False, 'excludeParents': True, 'excludeLabels': []},
        'calendar': {'timezone': 'UTC', 'workdays': [1, 2, 3, 4, 5], 'holidays': []},
        'refresh': {'staleAfterSeconds': 900, 'maxItems': 2000},
    }


def snapshot_item(number, **changes):
    item = {
        'itemId': f'item-{number}', 'number': number, 'title': f'Issue {number}',
        'url': f'https://github.com/owner/name/issues/{number}', 'repository': 'owner/name',
        'status': 'todo', 'statusId': 'opt-t', 'statusName': 'Todo', 'iterationId': None,
        'priority': None, 'estimate': None, 'parentUrl': None, 'blockedBy': [],
        'hasSubIssues': False, 'issueState': 'OPEN', 'stateReason': None,
        'excluded': False, 'exclusionReason': None,
    }
    item.update(changes)
    return item


class AutomationSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.environment = mock.patch.dict(os.environ, {'CAO_AUTH_LOCAL_TOKEN': 'test-token'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.assertIsNotNone(importlib.util.find_spec('tools.council_automation'), 'automation module is missing')
        self.automation = importlib.import_module('tools.council_automation')
        config_path = self.root / '.ai/council/project.json'
        config_path.parent.mkdir(parents=True)
        config_path.write_text(json.dumps({'delivery': delivery_config()}))
        self.snapshot = {
            'schema': 1, 'project': {'id': 'PVT_test'}, 'repository': 'owner/name',
            'observedAt': datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z'), 'complete': True,
            'items': [snapshot_item(1, blockedBy=[{'number': 9, 'state': 'OPEN'}]), snapshot_item(2)],
            'iterations': [], 'coverage': {}, 'errors': [],
        }
        runtime = self.root / '.ai/council/runtime/github'
        runtime.mkdir(parents=True)
        (runtime / 'snapshot.json').write_text(json.dumps(self.snapshot))
        plan = council_planning.create_item(self.root, {
            'key': 'DOC-002', 'title': 'Eligible leaf', 'description': '', 'kind': 'feature',
            'priority': 'high', 'parent': '', 'dependsOn': [], 'milestone': '',
        }, council_planning.load_plan(self.root)['revision'])
        self.plan = council_planning.approve_plan(self.root, plan['revision'], 'human-owner')
        journal = council_publish.new_journal('owner/name', self.plan['revision'])
        journal['status'] = 'complete'
        journal['items']['DOC-002'] = {
            'number': 2, 'id': 1002, 'nodeId': 'node-2',
            'url': 'https://github.com/owner/name/issues/2', 'contentHash': 'a' * 64, 'milestoneNumber': None,
        }
        council_publish.write_journal(self.root, journal)
        (self.root / 'openspec/changes/add-focused').mkdir(parents=True)

    def write_snapshot(self):
        path = self.root / '.ai/council/runtime/github/snapshot.json'
        path.write_text(json.dumps(self.snapshot))

    def test_next_selects_eligible_approved_leaf_without_runtime_writes(self):
        self.snapshot['items'].extend([
            snapshot_item(3, hasSubIssues=True), snapshot_item(4, issueState='CLOSED'),
            snapshot_item(5, excluded=True),
        ])
        self.write_snapshot()
        before = {str(path): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        selected = self.automation.select_next(self.root, now=NOW)
        self.assertEqual(selected['issue'], 'owner/name#2')
        self.assertEqual(selected['key'], 'DOC-002')
        self.assertEqual(selected['change'], 'add-focused')
        self.assertEqual(selected['revision'], self.plan['revision'])
        after = {str(path): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        self.assertEqual(after, before)

    def test_stale_blocked_closed_parent_and_unmapped_items_are_not_selected(self):
        cases = (
            {'blockedBy': [{'number': 1, 'state': 'OPEN'}]},
            {'issueState': 'CLOSED'},
            {'hasSubIssues': True},
            {'excluded': True},
            {'statusId': 'unknown'},
        )
        for change in cases:
            with self.subTest(change=change):
                self.snapshot['items'] = [snapshot_item(2, **change)]
                self.write_snapshot()
                with self.assertRaises(self.automation.AutomationError):
                    self.automation.select_next(self.root, now=NOW)
        self.snapshot['items'] = [snapshot_item(2)]
        self.snapshot['observedAt'] = '2026-12-06T12:00:00Z'
        self.write_snapshot()
        with self.assertRaises(self.automation.AutomationError):
            self.automation.select_next(self.root, now=NOW + datetime.timedelta(hours=1))

    def test_unapproved_or_mismatched_publication_cannot_be_selected(self):
        current = council_planning.load_plan(self.root)
        item = dict(current['items'][0], title='Changed after approval')
        council_planning.update_item(self.root, 'DOC-002', item, current['revision'])
        with self.assertRaises(self.automation.AutomationError):
            self.automation.select_next(self.root, now=NOW)
        journal_path = self.root / '.ai/council/runtime/publication.json'
        journal = json.loads(journal_path.read_text())
        journal['items']['DOC-002']['number'] = 99
        journal_path.write_text(json.dumps(journal))
        with self.assertRaises(self.automation.AutomationError):
            self.automation.select_next(self.root, now=NOW)

    def test_active_change_must_be_unique_or_explicit(self):
        (self.root / 'openspec/changes/add-other').mkdir(parents=True)
        with self.assertRaises(self.automation.AutomationError):
            self.automation.select_next(self.root, now=NOW)
        selected = self.automation.select_next(self.root, change='add-focused', now=NOW)
        self.assertEqual(selected['change'], 'add-focused')
        with self.assertRaises(self.automation.AutomationError):
            self.automation.select_next(self.root, change='missing', now=NOW)

    def test_issue_parser_requires_exact_configured_identity(self):
        self.assertEqual(self.automation.parse_issue('owner/name#2'), ('owner/name', 2))
        for value in ('owner/name', 'owner/name#0', 'other/name#2', 'owner/name#2/extra', '', None):
            with self.subTest(value=value):
                with self.assertRaises(self.automation.AutomationError):
                    self.automation.parse_issue(value, 'owner/name')

    def init_git(self):
        (self.root / 'README.md').write_text('Test repository\n')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        subprocess.run(['git', '-C', str(self.root), 'add', 'README.md'], check=True)
        subprocess.run([
            'git', '-C', str(self.root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
            'commit', '-q', '-m', 'Initial',
        ], check=True)
        return subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'HEAD'], text=True).strip()

    def write_run(self, selected, role, worktree):
        session = f'cao-{role}'
        incarnation = f'inc-{role}'
        record = {
            'schema': 1, 'runId': council_runs.exact_run_id(session, incarnation),
            'repository': str(self.root.resolve()), 'issue': selected['issue'], 'change': selected['change'],
            'terminalId': 'abc12345' if role == 'implementer' else 'def67890',
            'sessionName': session, 'incarnation': incarnation, 'role': role,
            'provider': 'kimi_cli' if role == 'implementer' else 'codex', 'model': 'unknown',
            'worktree': str(worktree), 'firstSeenAt': '2026-12-06T12:00:00Z', 'lastSeenAt': '2026-12-06T12:00:00Z',
        }
        return council_runs.write_record(self.root, record)

    def test_real_git_worktrees_are_isolated_and_review_uses_exact_implementation_revision(self):
        initial = self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        implementation = self.automation.prepare_worktree(self.root, selected, 'implementer')
        self.assertEqual(implementation['state'], 'prepared')
        self.assertEqual(implementation['head'], initial)
        worktree = pathlib.Path(implementation['worktree'])
        self.assertTrue(worktree.is_dir())
        (worktree / 'feature.txt').write_text('implementation\n')
        subprocess.run(['git', '-C', str(worktree), 'add', 'feature.txt'], check=True)
        subprocess.run(['git', '-C', str(worktree), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q', '-m', 'Implement'], check=True)
        implementation_head = subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', 'HEAD'], text=True).strip()
        self.write_run(selected, 'implementer', worktree)
        review = self.automation.prepare_worktree(self.root, selected, 'reviewer')
        self.assertNotEqual(review['worktree'], implementation['worktree'])
        self.assertEqual(review['baseRevision'], implementation_head)
        self.assertNotEqual(review['branch'], implementation['branch'])
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.root), 'rev-parse', 'main'], text=True).strip(), initial)

    def test_launch_repairs_worktree_metadata_for_the_current_environment(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        worktree = pathlib.Path(prepared['worktree'])
        git_dir = pathlib.Path(subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', '--git-dir'], text=True).strip())
        (worktree / '.git').write_text(f'gitdir: /workspace/.git/worktrees/{worktree.name}\n')
        (git_dir / 'gitdir').write_text(f'/workspace/.cao/worktrees/{worktree.name}/.git\n')
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        def provider(arguments):
            subprocess.run(['git', '-C', str(worktree), 'status', '--porcelain'], check=True, capture_output=True)
        result = self.automation.launch_internal(
            self.root, prepared, runner=provider,
            terminal_lister=lambda session: [{'id': 'abc12345'}],
            terminal_reader=lambda terminal_id: self.terminal(prepared), session='council-test',
        )
        self.assertEqual(result['state'], 'launched')

    def test_dirty_or_existing_run_is_preserved_without_duplicate_launch(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        worktree = pathlib.Path(prepared['worktree'])
        (worktree / 'dirty.txt').write_text('preserve me\n')
        with self.assertRaises(self.automation.AutomationError):
            self.automation.prepare_worktree(self.root, selected, 'implementer')
        self.assertEqual((worktree / 'dirty.txt').read_text(), 'preserve me\n')
        (worktree / 'dirty.txt').unlink()
        self.write_run(selected, 'implementer', worktree)
        repeated = self.automation.prepare_worktree(self.root, selected, 'implementer')
        self.assertEqual(repeated['state'], 'already-launched')
        self.assertEqual(repeated['runId'], council_runs.exact_run_id('cao-implementer', 'inc-implementer'))

    def terminal(self, prepared, terminal_id='abc12345', **changes):
        session = prepared.get('session') or 'council-test'
        current = {
            'id': terminal_id, 'session_name': session, 'session_incarnation_id': 'inc-1',
            'provider': 'kimi_cli' if prepared['role'] == 'implementer' else 'codex',
            'model': 'unknown', 'worktree': prepared['worktree'], 'status': 'processing',
        }
        current.update(changes)
        return current

    def test_cao_launch_uses_bounded_api_without_recursive_docker_or_tool_flags(self):
        from tools import council_automation
        with mock.patch.object(council_automation, 'cao_request', return_value={'id': 'abc12345'}) as request, \
                mock.patch.object(council_automation.subprocess, 'run', side_effect=AssertionError('local CLI used')):
            council_automation.cao_runner([
                'cao', 'launch', '--agents', 'kimi', '--provider', 'kimi_cli',
                '--session-name', 'council-m5-42-implementer-abcd1234', '--working-directory', '/workspace/.cao/worktrees/42',
                '--headless', '--async', 'Implement the exact issue',
            ])
        method, path, payload = request.call_args.args
        self.assertEqual(method, 'POST')
        self.assertTrue(path.startswith('/sessions?'))
        self.assertIn('session_name=council-m5-42-implementer-abcd1234', path)
        self.assertIn('idempotency_key=council-m5-42-implementer-abcd1234', path)
        self.assertEqual(payload, {'initial_message': 'Implement the exact issue'})
        self.assertNotIn('allowed_tools', payload)
        self.assertNotIn('allowed_tools=', path)

    def test_cao_launch_uses_fixed_safe_arguments_and_writes_exact_role_record(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        calls = []
        current = self.terminal(prepared)
        result = self.automation.launch_internal(
            self.root, prepared, runner=lambda args: calls.append(args),
            terminal_lister=lambda session: [{'id': 'abc12345'}], terminal_reader=lambda terminal_id: current,
            session='council-test',
        )
        self.assertEqual(result['state'], 'launched')
        self.assertEqual(calls[0][:2], ['cao', 'launch'])
        self.assertIn('--headless', calls[0])
        self.assertIn('--async', calls[0])
        self.assertIn('--provider', calls[0])
        self.assertIn('kimi_cli', calls[0])
        self.assertIn(prepared['worktree'], calls[0])
        self.assertNotIn('--yolo', calls[0])
        self.assertNotIn('--auto-approve', calls[0])
        self.assertIn('developer', calls[0])
        self.assertLess(len(calls[0][-1]), 4096)
        records = council_runs.load_records(self.root)['runs']
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['role'], 'implementer')
        self.assertEqual(records[0]['sessionName'], 'council-test')
        self.assertEqual(records[0]['incarnation'], 'inc-1')
        calls.clear()
        repeated = self.automation.launch_internal(
            self.root, dict(prepared, state='already-launched', runId=records[0]['runId']),
            runner=lambda args: calls.append(args), terminal_lister=lambda session: [],
            terminal_reader=lambda terminal_id: current,
        )
        self.assertEqual(repeated['state'], 'already-launched')
        self.assertEqual(calls, [])

    def test_cao_prefixed_session_is_reconciled_and_recorded(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        current = self.terminal(prepared, session_name='cao-council-test', worktree=None, working_directory=None)
        def request(method, path, payload=None):
            if path == '/sessions/council-test/terminals':
                return []
            if path == '/sessions/cao-council-test/terminals':
                return [{'id': 'abc12345'}]
            if path == '/terminals/abc12345/working-directory':
                return {'working_directory': prepared['worktree']}
            raise AssertionError(path)
        with mock.patch.object(self.automation, 'cao_request', side_effect=request):
            result = self.automation.record_matching_terminal(
                self.root, prepared, 'council-test', self.automation.read_session_terminals,
                lambda terminal_id: current,
            )
        self.assertEqual(result['state'], 'launched')
        records = council_runs.load_records(self.root)['runs']
        self.assertEqual(records[0]['sessionName'], 'cao-council-test')
        self.assertEqual(records[0]['worktree'], prepared['worktree'])
        self.assertEqual(self.automation.matching_runs(self.root, prepared, 'implementer', pathlib.Path(prepared['worktree']))[0]['runId'], records[0]['runId'])
        repeated = self.automation.prepare_worktree(self.root, selected, 'implementer')
        self.assertEqual(repeated['state'], 'already-launched')

    def test_failed_or_ambiguous_launch_preserves_worktree_without_success_record(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        def failed(args):
            raise OSError('provider unavailable')
        with self.assertRaises(self.automation.AutomationUncertain):
            self.automation.launch_internal(
                self.root, prepared, runner=failed, terminal_lister=lambda session: [],
                terminal_reader=lambda terminal_id: self.terminal(prepared), session='council-test',
            )
        self.assertEqual(council_runs.load_records(self.root)['runs'], [])
        self.assertTrue(pathlib.Path(prepared['worktree']).is_dir())
        current = self.terminal(prepared, worktree=str(self.root / 'other'))
        with self.assertRaises(self.automation.AutomationError):
            self.automation.launch_internal(
                self.root, prepared, runner=lambda args: None,
                terminal_lister=lambda session: [{'id': 'abc12345'}], terminal_reader=lambda terminal_id: current,
            )
        self.assertEqual(council_runs.load_records(self.root)['runs'], [])

    def test_same_session_retry_reconciles_without_second_provider_launch(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        current = self.terminal(prepared)
        calls = []
        result = self.automation.launch_internal(
            self.root, prepared, runner=lambda args: calls.append(args),
            terminal_lister=lambda session: [{'id': 'abc12345'}], terminal_reader=lambda terminal_id: current,
            session='council-test', reconcile=True,
        )
        self.assertEqual(result['state'], 'launched')
        self.assertEqual(calls, [])
        self.assertEqual(council_runs.load_records(self.root)['runs'][0]['sessionName'], 'council-test')

    def test_concurrent_launch_is_serialized_to_one_terminal_and_run(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        current = self.terminal(prepared)
        calls = []
        barrier = threading.Barrier(2)
        def runner(arguments):
            calls.append(arguments)
            import time
            time.sleep(0.1)
        def launch():
            barrier.wait()
            return self.automation.launch_internal(
                self.root, prepared, runner=runner, terminal_lister=lambda session: [{'id': 'abc12345'}],
                terminal_reader=lambda terminal_id: current, session='council-test',
            )
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda index: launch(), range(2)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(sorted(result['state'] for result in results), ['already-launched', 'launched'])
        self.assertEqual(len(council_runs.load_records(self.root)['runs']), 1)

    def test_host_implement_uses_fixed_docker_arguments_and_preserves_prepared_worktree(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        calls = []
        def runner(root, arguments):
            calls.append(arguments)
            worktree = arguments[arguments.index('--worktree') + 1]
            host_worktree = pathlib.Path(root) / pathlib.PurePosixPath(worktree).relative_to('/workspace')
            record = self.write_run(selected, 'implementer', host_worktree)
            return {'state': 'launched', 'runId': record['runId'], 'session': 'council-test'}
        result = self.automation.run_command(
            'implement', selected['issue'], root=self.root, change='add-focused', host_runner=runner,
        )
        self.assertEqual(result['state'], 'launched')
        arguments = calls[0]
        self.assertEqual(arguments[:2], ['launch-internal', '--role'])
        self.assertIn('--role', arguments)
        self.assertIn('implementer', arguments)
        self.assertNotIn('--yolo', arguments)
        container_worktree = arguments[arguments.index('--worktree') + 1]
        self.assertTrue(container_worktree.startswith('/workspace/.cao/worktrees/'))
        self.assertTrue((self.root / '.cao/worktrees/2-add-focused-implementer').is_dir())
        repeated = self.automation.run_command(
            'implement', selected['issue'], root=self.root, change='add-focused', host_runner=runner,
        )
        self.assertEqual(repeated['state'], 'already-launched')
        self.assertEqual(len(calls), 1)

    def test_launch_revalidates_current_approval_and_clean_worktree(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        current = council_planning.load_plan(self.root)
        item = dict(current['items'][0], title='Stale after preparation')
        council_planning.update_item(self.root, 'DOC-002', item, current['revision'])
        calls = []
        with self.assertRaises(self.automation.AutomationError):
            self.automation.launch_internal(
                self.root, prepared, runner=lambda args: calls.append(args), terminal_lister=lambda session: [],
                terminal_reader=lambda terminal_id: self.terminal(prepared), session='council-test',
            )
        self.assertEqual(calls, [])
        council_planning.approve_plan(self.root, council_planning.load_plan(self.root)['revision'], 'human-owner')
        (pathlib.Path(prepared['worktree']) / 'dirty.txt').write_text('preserve\n')
        with self.assertRaises(self.automation.AutomationError):
            self.automation.launch_internal(
                self.root, prepared, runner=lambda args: calls.append(args), terminal_lister=lambda session: [],
                terminal_reader=lambda terminal_id: self.terminal(prepared), session='council-test',
            )
        self.assertEqual(calls, [])
        self.assertEqual((pathlib.Path(prepared['worktree']) / 'dirty.txt').read_text(), 'preserve\n')

    def test_dirty_implementation_cannot_be_omitted_from_review(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        implementation = self.automation.prepare_worktree(self.root, selected, 'implementer')
        worktree = pathlib.Path(implementation['worktree'])
        self.write_run(selected, 'implementer', worktree)
        (worktree / 'uncommitted.txt').write_text('must be reviewed\n')
        with self.assertRaises(self.automation.AutomationError):
            self.automation.prepare_worktree(self.root, selected, 'reviewer')
        self.assertEqual((worktree / 'uncommitted.txt').read_text(), 'must be reviewed\n')

    def test_post_launch_read_failure_is_uncertain_with_exact_session(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        prepared = self.automation.prepare_worktree(self.root, selected, 'implementer')
        def unavailable(session):
            raise self.automation.AutomationError('terminal read failed')
        with self.assertRaises(self.automation.AutomationUncertain) as captured:
            self.automation.launch_internal(
                self.root, prepared, runner=lambda args: None, terminal_lister=unavailable,
                terminal_reader=lambda terminal_id: self.terminal(prepared), session='council-test',
            )
        self.assertEqual(captured.exception.session, 'council-test')
        self.assertEqual(council_runs.load_records(self.root)['runs'], [])

    def test_current_publication_uses_bounded_file_read(self):
        with mock.patch.object(pathlib.Path, 'read_bytes', side_effect=AssertionError('unbounded read_bytes used')):
            plan, journal = self.automation.current_publication(self.root, 'owner/name')
        self.assertEqual(plan['revision'], self.plan['revision'])
        self.assertEqual(journal['status'], 'complete')

    def test_host_retry_and_review_read_translated_workspace_run_records(self):
        self.init_git()
        selected = self.automation.select_next(self.root, now=NOW)
        implementation = self.automation.prepare_worktree(self.root, selected, 'implementer')
        worktree = pathlib.Path(implementation['worktree'])
        record = self.write_run(selected, 'implementer', worktree)
        path = self.root / '.ai/council/runtime/runs' / f"{record['runId']}.json"
        internal = dict(record, repository='/workspace', worktree='/workspace/.cao/worktrees/2-add-focused-implementer')
        path.write_text(json.dumps(internal))
        repeated = self.automation.prepare_worktree(self.root, selected, 'implementer')
        self.assertEqual(repeated['state'], 'already-launched')
        self.assertEqual(repeated['runId'], record['runId'])
        review = self.automation.prepare_worktree(self.root, selected, 'reviewer')
        self.assertEqual(review['baseRevision'], implementation['head'])
        self.assertNotEqual(review['worktree'], implementation['worktree'])

    def test_next_main_executes_and_outputs_selected_issue(self):
        output = io.StringIO()
        with mock.patch.object(sys.stdout, 'write', side_effect=output.write):
            result = self.automation.main(['--root', str(self.root), 'next'])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue())['issue'], 'owner/name#2')

    def test_compose_launch_uses_namespaced_fixed_docker_command(self):
        result = mock.Mock(stdout='{"state":"launched","runId":"abc"}', returncode=0)
        with mock.patch.object(self.automation.subprocess, 'run', return_value=result) as process:
            payload = self.automation.compose_launch(self.root, ['launch-internal'])
        self.assertEqual(payload['state'], 'launched')
        command = process.call_args.args[0]
        self.assertEqual(command[:2], ['docker', 'compose'])
        self.assertIn('--project-name', command)
        self.assertIn('exec', command)
        self.assertIn('council', command)
        self.assertEqual(command[-1], 'launch-internal')
        self.assertNotIn('--yolo', command)
        with mock.patch.object(
            self.automation.subprocess, 'run',
            side_effect=subprocess.CalledProcessError(1, ['docker'], stderr='lost output'),
        ):
            with self.assertRaises(self.automation.AutomationUncertain) as captured:
                self.automation.compose_launch(self.root, ['launch-internal', '--session', 'council-test'])
        self.assertEqual(captured.exception.session, 'council-test')


if __name__ == '__main__':
    unittest.main()
