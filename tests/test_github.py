import copy
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from tools.council_github import (
    GitHubReadError,
    TransportResult,
    collect,
    discover,
    check,
    execute_query,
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
        self.assertNotIn('after', transport.calls[0]['body']['variables'])
        self.assertEqual(transport.calls[1]['body']['variables']['after'], 'cursor-1')
        self.assertIn('query', transport.calls[0]['body']['query'])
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


if __name__ == '__main__':
    unittest.main()
