import copy
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import council_github_app
from tools.council_github import (
    GitHubReadError,
    TransportResult,
    collect,
    discover,
    check,
    execute_query,
    normalize_item,
    operation_credential,
    read_runtime_json,
    sync,
    write_runtime_json,
)


FIXTURES = pathlib.Path(__file__).resolve().parent / 'fixtures/github'
TOKEN_VALUE = 'fake-token-value'


def fixture(name):
    return json.loads((FIXTURES / f'{name}.json').read_text())


def config():
    return {
        'version': 1,
        'repository': 'owner/name',
        'project': {'ownerType': 'user', 'owner': 'login', 'number': 21, 'id': 'PVT_test'},
        'fields': {
            'status': {'id': 'PVTSSF_test', 'categories': {'todo': ['opt-t'], 'inProgress': ['opt-i'], 'review': [], 'blocked': [], 'done': ['opt-d']}},
            'iteration': {'id': 'PVTIF_test'}, 'priority': None, 'estimate': None,
        },
        'selectedIterationId': None,
        'eligibility': {'includePullRequests': False, 'includeDrafts': False, 'excludeParents': True, 'excludeLabels': []},
        'calendar': {'timezone': 'UTC', 'workdays': [1, 2, 3, 4, 5], 'holidays': []},
        'refresh': {'staleAfterSeconds': 900, 'maxItems': 2000},
    }


class FakeTransport:
    def __init__(self, responses, scopes='read:project'):
        self.responses = responses
        self.scopes = scopes
        self.calls = []

    def __call__(self, request, timeout, max_bytes):
        self.calls.append({'url': request.full_url, 'method': request.method, 'headers': dict(request.header_items()), 'body': json.loads(request.data)})
        response = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(response, BaseException):
            raise response
        if isinstance(response, TransportResult):
            return response
        return TransportResult(200, {'X-OAuth-Scopes': self.scopes}, json.dumps(response).encode())


class CursorTransport(FakeTransport):
    def __call__(self, request, timeout, max_bytes):
        response = copy.deepcopy(self.responses[0])
        items = response['data']['user']['projectV2']['items']
        items['nodes'] = []
        items['pageInfo'] = {'hasNextPage': True, 'endCursor': f'cursor-{len(self.calls) + 1}'}
        self.calls.append({'url': request.full_url, 'method': request.method, 'headers': {}, 'body': {}})
        return TransportResult(200, {'X-OAuth-Scopes': self.scopes}, json.dumps(response).encode())


class GitHubCollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.token_path = pathlib.Path(self.tmp.name) / 'token'
        self.token_path.write_text(TOKEN_VALUE)
        self.token_path.chmod(0o600)
        self.env = patch.dict(os.environ, {'AI_COUNCIL_GITHUB_TOKEN_FILE': str(self.token_path), 'GH_TOKEN': 'must-not-be-used'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.project_credentials = patch('tools.council_project_credentials.available', return_value=False)
        self.project_credentials.start()
        self.addCleanup(self.project_credentials.stop)

    def assert_sanitized(self, error):
        self.assertNotIn(TOKEN_VALUE, str(error))
        self.assertNotIn('must-not-be-used', str(error))

    def test_collect_paginates_real_graphql_pages(self):
        transport = FakeTransport([fixture('page-1'), fixture('page-2')])
        snapshot = collect(config(), transport)
        self.assertTrue(snapshot['complete'])
        self.assertEqual(len(snapshot['items']), 2)
        self.assertEqual(snapshot['iterations'][0]['id'], 'iter-1')
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(transport.calls[0]['url'], 'https://api.github.com/graphql')
        self.assertEqual(transport.calls[0]['method'], 'POST')
        self.assertEqual(transport.calls[0]['headers']['Authorization'], f'Bearer {TOKEN_VALUE}')
        self.assertEqual(transport.calls[0]['headers'].get('User-agent'), 'ai-council/1.0')
        self.assertNotIn('after', transport.calls[0]['body']['variables'])
        self.assertEqual(transport.calls[1]['body']['variables']['after'], 'cursor-1')
        self.assertIn('query', transport.calls[0]['body']['query'])
        self.assertNotIn('userOrOrganization:', transport.calls[0]['body']['query'])
        self.assertIn('archivedStates: [ARCHIVED, NOT_ARCHIVED]', transport.calls[0]['body']['query'])
        self.assertNotIn('mutation', transport.calls[0]['body']['query'].lower())

    def test_discover_and_check_live_schema(self):
        transport = FakeTransport([fixture('page-1')])
        result = discover(config(), transport)
        self.assertEqual(result['project']['id'], 'PVT_test')
        self.assertEqual(result['fields'][0]['id'], 'PVTSSF_test')
        self.assertEqual(result['iterations'][0]['id'], 'iter-1')
        self.assertEqual(check(config(), FakeTransport([fixture('page-1')])), [])
        invalid = config()
        invalid['fields']['status']['categories']['done'] = ['missing-option']
        self.assertTrue(check(invalid, FakeTransport([fixture('page-1')])))

    def test_discover_organization_uses_matching_query_and_response(self):
        payload = fixture('page-1')
        payload['data']['organization'] = payload['data'].pop('user')
        organization = config()
        organization['project']['ownerType'] = 'organization'
        organization['project']['owner'] = 'example-org'
        transport = FakeTransport([payload])
        result = discover(organization, transport)
        self.assertEqual(result['project']['id'], 'PVT_test')
        query = transport.calls[0]['body']['query']
        self.assertIn('organization(login: $owner)', query)
        self.assertNotIn('userOrOrganization:', query)

    def test_direct_cli_entry_point_supports_documented_commands(self):
        environment = os.environ.copy()
        environment.pop('PYTHONPATH', None)
        for command in ('discover', 'check', 'sync'):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, 'tools/council_github.py', command, '--help'],
                    cwd=pathlib.Path(__file__).resolve().parents[1], env=environment,
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_mutation_is_refused_before_transport(self):
        transport = FakeTransport([])
        with self.assertRaises(GitHubReadError) as caught:
            execute_query('mutation { addProjectV2ItemById }', {}, TOKEN_VALUE, transport)
        self.assertEqual(transport.calls, [])
        self.assert_sanitized(caught.exception)

    def test_duplicate_items_and_repeated_cursor_fail(self):
        duplicate = copy.deepcopy(fixture('page-1'))
        duplicate['data']['user']['projectV2']['items']['pageInfo'] = {'hasNextPage': False, 'endCursor': 'cursor-2'}
        with self.assertRaises(ValueError):
            collect(config(), FakeTransport([fixture('page-1'), duplicate]))
        with self.assertRaises(GitHubReadError):
            collect(config(), FakeTransport([fixture('page-1')]))

    def test_nested_label_and_dependency_pages_fail_partial(self):
        for connection in ('labels', 'blockedBy'):
            with self.subTest(connection=connection):
                first = fixture('page-1')
                first['data']['user']['projectV2']['items']['nodes'][0]['content'][connection]['pageInfo'] = {'hasNextPage': True}
                with self.assertRaises(GitHubReadError) as caught:
                    collect(config(), FakeTransport([first, fixture('page-2')]))
                self.assertEqual(caught.exception.code, 'partial')
                self.assertIn(connection, str(caught.exception))

    def test_missing_nested_connections_normalize_as_empty(self):
        for content in (
            {'__typename': 'PullRequest', 'number': 11, 'title': 'PR', 'url': 'https://github.com/owner/name/pull/11', 'repository': {'nameWithOwner': 'owner/name'}},
            {'__typename': 'Issue', 'number': 12, 'title': 'Issue', 'url': 'https://github.com/owner/name/issues/12', 'repository': {'nameWithOwner': 'owner/name'}, 'labels': None, 'blockedBy': None},
        ):
            with self.subTest(typename=content['__typename']):
                normalized = normalize_item({
                    'id': 'item', 'type': 'PULL_REQUEST' if content['__typename'] == 'PullRequest' else 'ISSUE',
                    'isArchived': False, 'fieldValues': {'pageInfo': {'hasNextPage': False}, 'nodes': []},
                    'content': content,
                }, config())
                self.assertEqual(normalized['labels'], [])
                self.assertEqual(normalized['blockedBy'], [])

    def test_private_repository_requires_minimum_read_scope(self):
        pages = [fixture('page-1'), fixture('page-2')]
        for page in pages:
            page['data']['repository'] = {'nameWithOwner': 'owner/name', 'isPrivate': True}
        with self.assertRaises(GitHubReadError) as caught:
            collect(config(), FakeTransport(pages, scopes='read:project'))
        self.assertEqual(caught.exception.code, 'auth-error')
        snapshot = collect(config(), FakeTransport(pages, scopes='read:project, repo'))
        self.assertTrue(snapshot['complete'])

    def test_page_and_item_bounds(self):
        with self.assertRaises(GitHubReadError) as caught:
            collect(config(), CursorTransport([fixture('page-1')]))
        self.assertIn('page', str(caught.exception).lower())
        limited = config()
        limited['refresh']['maxItems'] = 1
        with self.assertRaises(ValueError):
            collect(limited, FakeTransport([fixture('page-1'), fixture('page-2')]))

    def test_partial_malformed_oversize_and_timeout_fail(self):
        cases = (
            fixture('partial-error'),
            TransportResult(200, {'X-OAuth-Scopes': 'read:project'}, b'{invalid'),
            TransportResult(200, {'X-OAuth-Scopes': 'read:project'}, b' ' * (1024 * 1024 + 1)),
            TimeoutError('timeout'),
        )
        for response in cases:
            with self.subTest(response=type(response).__name__):
                with self.assertRaises(GitHubReadError) as caught:
                    collect(config(), FakeTransport([response]))
                self.assert_sanitized(caught.exception)

    def test_auth_rate_limit_and_server_errors_are_classified(self):
        cases = (
            (401, {}, 'auth-error'),
            (403, {'X-RateLimit-Remaining': '0'}, 'rate-limited'),
            (429, {'Retry-After': '60'}, 'rate-limited'),
            (500, {}, 'error'),
        )
        for status, extra_headers, code in cases:
            with self.subTest(status=status):
                headers = {'X-OAuth-Scopes': 'read:project', **extra_headers}
                response = TransportResult(status, headers, b'{}')
                with self.assertRaises(GitHubReadError) as caught:
                    collect(config(), FakeTransport([response]))
                self.assertEqual(caught.exception.code, code)
                self.assert_sanitized(caught.exception)

    def test_secondary_rate_limit_preserves_retry_after(self):
        response = TransportResult(403, {'X-OAuth-Scopes': 'read:project', 'Retry-After': '120'}, b'{}')
        with self.assertRaises(GitHubReadError) as caught:
            collect(config(), FakeTransport([response]))
        self.assertEqual(caught.exception.code, 'rate-limited')
        self.assertEqual(caught.exception.retry_after, '120')

    def test_rejected_credential_precedes_scope_validation(self):
        transport = FakeTransport([TransportResult(401, {}, b'{}')], scopes='')
        with self.assertRaises(GitHubReadError) as caught:
            collect(config(), transport)
        self.assertEqual(caught.exception.code, 'auth-error')
        self.assertEqual(str(caught.exception), 'GitHub credential was rejected')

    def test_token_file_and_scope_fail_closed(self):
        self.token_path.chmod(0o644)
        with self.assertRaises(GitHubReadError):
            collect(config(), FakeTransport([fixture('page-1')]))
        self.token_path.chmod(0o600)
        with self.assertRaises(GitHubReadError):
            collect(config(), FakeTransport([fixture('page-1')], scopes='project'))
        with self.assertRaises(GitHubReadError):
            collect(config(), FakeTransport([fixture('page-1')], scopes=''))
        os.environ['AI_COUNCIL_GITHUB_TOKEN_FILE'] = str(pathlib.Path(self.tmp.name) / 'missing')
        transport = FakeTransport([fixture('page-1')])
        with self.assertRaises(GitHubReadError):
            collect(config(), transport)
        self.assertEqual(transport.calls, [])

    def test_project_pat_collection_uses_exact_project_read_scope(self):
        transport = FakeTransport([fixture('page-1'), fixture('page-2')])
        credential = {'value': 'ghp_project_read', 'source': 'project-pat'}
        snapshot = collect(config(), transport, credential=credential)
        self.assertTrue(snapshot['complete'])
        self.assertEqual(transport.calls[0]['headers']['Authorization'], 'Bearer ghp_project_read')

    def test_project_pat_private_repository_requires_no_repo_scope_broadening(self):
        page = fixture('page-1')
        page['data']['repository']['isPrivate'] = True
        with self.assertRaises(GitHubReadError):
            collect(config(), FakeTransport([page]), credential={'value': 'ghp_project_read', 'source': 'project-pat'})

    def test_operation_credential_prefers_available_project_pat(self):
        expected = {'value': 'ghp_project_read', 'source': 'project-pat'}
        with patch('tools.council_project_credentials.available', return_value=True), \
                patch('tools.council_project_credentials.load', return_value=expected) as load:
            self.assertEqual(operation_credential(config()), expected)
        load.assert_called_once_with('project-read', config())

    def test_app_ready_collection_uses_broker_credential_without_pat_headers(self):
        configured = config()
        configured['authStatus'] = 'app-ready'
        pages = [fixture('page-1'), fixture('page-2')]
        for page in pages:
            page['data']['repository']['isPrivate'] = True
        transport = FakeTransport(pages, scopes='')
        credential = {'value': 'ghs_test_credential', 'source': 'github-app', 'operation': 'delivery-read'}
        snapshot = collect(configured, transport, credential=credential)
        self.assertTrue(snapshot['complete'])
        self.assertEqual(transport.calls[0]['headers']['Authorization'], 'Bearer ghs_test_credential')

    def test_app_broker_failure_preserves_last_complete_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            self.write_project_config(root)
            sync(root, FakeTransport([fixture('page-1'), fixture('page-2')]))
            path = root / '.ai/council/runtime/github/snapshot.json'
            original = path.read_bytes()
            configured = config()
            configured['authStatus'] = 'app-ready'
            configured['app'] = {'appId': '12345', 'installationId': 777}
            self.write_project_config(root, configured)
            with patch('tools.council_github.council_github_app.issue_credential', side_effect=council_github_app.AppError('credential unavailable')) as issue:
                result = sync(root, FakeTransport([]))
            self.assertEqual(result['state'], 'auth-error')
            self.assertEqual(path.read_bytes(), original)
            issue.assert_called_once_with('owner/name', 'delivery-read', expected_app='12345', expected_installation=777)

    def write_project_config(self, root, value=None):
        path = root / '.ai/council/project.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'delivery': value or config()}))

    def test_sync_writes_complete_private_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            self.write_project_config(root)
            snapshot = sync(root, FakeTransport([fixture('page-1'), fixture('page-2')]))
            self.assertTrue(snapshot['complete'])
            path = root / '.ai/council/runtime/github/snapshot.json'
            self.assertEqual(len(read_runtime_json(root, 'snapshot.json')['items']), 2)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.parent.parent.stat().st_mode), 0o700)
            self.assertEqual((root / '.ai/council/runtime/.gitignore').read_text(), '*\n')
            attempt = read_runtime_json(root, 'last-attempt.json')
            self.assertEqual(attempt['state'], 'fresh')
            history = list((root / '.ai/council/runtime/history').glob('*.json'))
            self.assertEqual(len(history), 1)

    def test_partial_sync_preserves_last_complete_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            self.write_project_config(root)
            sync(root, FakeTransport([fixture('page-1'), fixture('page-2')]))
            path = root / '.ai/council/runtime/github/snapshot.json'
            original = path.read_bytes()
            history_before = [item.read_bytes() for item in (root / '.ai/council/runtime/history').glob('*.json')]
            result = sync(root, FakeTransport([fixture('partial-error')]))
            self.assertEqual(result['state'], 'partial')
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(read_runtime_json(root, 'last-attempt.json')['state'], 'partial')
            history = list((root / '.ai/council/runtime/history').glob('*.json'))
            self.assertEqual(len(history), 1)
            self.assertEqual([item.read_bytes() for item in history], history_before)

    def test_oversize_aggregate_snapshot_records_failure_and_preserves_complete_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            self.write_project_config(root)
            sync(root, FakeTransport([fixture('page-1'), fixture('page-2')]))
            path = root / '.ai/council/runtime/github/snapshot.json'
            original = path.read_bytes()
            oversized = [fixture('page-1'), fixture('page-2')]
            for page in oversized:
                page['data']['user']['projectV2']['items']['nodes'][0]['content']['title'] = 'x' * 580_000
            result = sync(root, FakeTransport(oversized))
            self.assertEqual(result['state'], 'error')
            self.assertIn('1 MiB', result['errors'][0])
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(read_runtime_json(root, 'last-attempt.json')['state'], 'error')

    def test_runtime_symlink_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            outside = root / 'outside'
            outside.mkdir()
            (root / '.ai/council').mkdir(parents=True)
            (root / '.ai/council/runtime').symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                write_runtime_json(root, 'github/snapshot.json', {'safe': True})
            self.assertEqual(list(outside.iterdir()), [])

    def test_sync_requires_configuration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            with self.assertRaises(GitHubReadError) as caught:
                sync(root, FakeTransport([]))
            self.assertEqual(caught.exception.code, 'config-invalid')
            self.assertIsNone(read_runtime_json(root, 'snapshot.json'))


if __name__ == '__main__':
    unittest.main()
