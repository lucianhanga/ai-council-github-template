import datetime
import json
import os
import pathlib
import tempfile
import unittest
import urllib.parse

from tools import council_project_credentials as credentials


class FakeProjectTransport:
    def __init__(self, owner='owner', project_id='P_1', number=7, scopes=None):
        self.owner = owner
        self.project_id = project_id
        self.number = number
        self.scopes = scopes or {}
        self.calls = []

    def __call__(self, method, path, payload=None, credential=None):
        self.calls.append((method, path, payload, credential))
        scope = self.scopes.get(credential, 'read:project')
        if method == 'GET' and path == '/user':
            return {'payload': {'login': self.owner}, 'headers': {'X-OAuth-Scopes': scope}}
        if method == 'POST' and path == '/graphql':
            return {
                'payload': {'data': {'user': {'login': self.owner, 'projectV2': {'id': self.project_id, 'number': self.number, 'title': 'Project'}}}},
                'headers': {'X-OAuth-Scopes': scope},
            }
        raise AssertionError((method, path))


class ProjectCredentialTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.now = 1765600000
        self.config = {
            'repository': 'owner/name',
            'project': {'ownerType': 'user', 'owner': 'owner', 'number': 7, 'id': 'P_1'},
        }
        self.read_token = 'ghp_' + 'a' * 30
        self.write_token = 'ghp_' + 'b' * 30
        self.transport = FakeProjectTransport(scopes={self.read_token: 'read:project', self.write_token: 'project'})
        self.expires = datetime.datetime.fromtimestamp(self.now + 30 * 86400, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')

    def test_preview_has_exact_scope_and_expiry_bounds(self):
        for role, scope in (('project-read', 'read:project'), ('project-write', 'project')):
            result = credentials.preview(role)
            self.assertEqual(result['scope'], scope)
            self.assertEqual(result['expirationDays'], 30)
            self.assertEqual(result['maximumExpirationDays'], 90)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(result['creationUrl']).query)
            self.assertEqual(query['scopes'], [scope])
            self.assertEqual(query['expiration'], ['30'])
            self.assertEqual(result['mutation'], 'not-attempted')

    def test_accept_and_load_separate_credentials_without_secret_metadata(self):
        accepted_read = credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        accepted_write = credentials.accept('project-write', self.write_token, self.expires, self.config, self.root, self.transport, now=self.now)
        self.assertEqual(accepted_read['scope'], 'read:project')
        self.assertEqual(accepted_write['scope'], 'project')
        loaded = credentials.load('project-read', self.config, self.root, self.transport, now=self.now)
        self.assertEqual(loaded['value'], self.read_token)
        self.assertEqual(loaded['source'], 'project-pat')
        self.assertEqual(loaded['repository'], 'owner/name')
        for role in ('project-read', 'project-write'):
            _, metadata = credentials.credential_paths(self.root, role)
            self.assertNotIn('ghp_', metadata.read_text())
            self.assertEqual(oct(metadata.stat().st_mode & 0o777), '0o600')

    def test_excess_or_malformed_scope_and_value_reuse_are_rejected(self):
        self.transport.scopes[self.read_token] = 'project, repo'
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        self.transport.scopes[self.read_token] = 'project'
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        self.transport.scopes[self.read_token] = 'read:project'
        credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-write', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', 'github_pat_' + 'a' * 30, self.expires, self.config, self.root, self.transport, now=self.now)

    def test_expiry_bounds_and_current_expiry_are_enforced(self):
        for days in (0, 91):
            expiry = datetime.datetime.fromtimestamp(self.now + days * 86400, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')
            with self.subTest(days=days):
                with self.assertRaises(credentials.ProjectCredentialError):
                    credentials.accept('project-read', self.read_token, expiry, self.config, self.root, self.transport, now=self.now)
        credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.load('project-read', self.config, self.root, self.transport, now=self.now + 31 * 86400)

    def test_wrong_project_owner_and_missing_scope_fail_closed(self):
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', self.read_token, self.expires, {**self.config, 'project': {**self.config['project'], 'id': 'P_other'}}, self.root, self.transport, now=self.now)
        self.transport.scopes[self.read_token] = ''
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)

    def test_unsafe_files_and_malformed_responses_fail_closed(self):
        credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        token_path, metadata_path = credentials.credential_paths(self.root, 'project-read')
        token_path.chmod(0o644)
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.load('project-read', self.config, self.root, self.transport, now=self.now)
        token_path.chmod(0o600)
        metadata_path.write_text('{bad json')
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.load('project-read', self.config, self.root, self.transport, now=self.now)
        def malformed(method, path, payload=None, credential=None):
            return {'payload': [], 'headers': {}}
        with self.assertRaises(credentials.ProjectCredentialError):
            credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, malformed, now=self.now)

    def test_revoke_removes_only_local_project_credentials(self):
        credentials.accept('project-read', self.read_token, self.expires, self.config, self.root, self.transport, now=self.now)
        result = credentials.revoke('project-read', self.root)
        self.assertEqual(result['remoteRevocation'], 'required-explicit')
        token_path, metadata_path = credentials.credential_paths(self.root, 'project-read')
        self.assertFalse(token_path.exists())
        self.assertFalse(metadata_path.exists())


if __name__ == '__main__':
    unittest.main()
