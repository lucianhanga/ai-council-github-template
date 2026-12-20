import argparse
import base64
import contextlib
import datetime
import io
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from tools import council_github_app as app
from tests.test_delivery import base_config


def isolate_home(test):
    patcher = mock.patch('pathlib.Path.home', return_value=pathlib.Path(test.temporary.name))
    patcher.start()
    test.addCleanup(patcher.stop)


class AppCommandTests(unittest.TestCase):
    def test_preview_is_local_and_describes_private_least_privilege_app(self):
        output = io.StringIO()
        with mock.patch('tools.council_github_app.store_manifest_preview_result', side_effect=lambda result: result), mock.patch('subprocess.run', side_effect=AssertionError('external command used')), contextlib.redirect_stdout(output):
            result = app.main(['preview', '--repository', 'owner/name'])
        self.assertEqual(result, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload['action'], 'preview')
        self.assertEqual(payload['repository'], 'owner/name')
        self.assertFalse(payload['manifest']['public'])
        self.assertFalse(payload['manifest']['hook_attributes']['active'])
        self.assertNotIn('token', output.getvalue().lower())
        self.assertNotIn('private-key', output.getvalue().lower())

    def test_project_pat_commands_validate_and_hide_token(self):
        config = {'repository': 'owner/name', 'project': {'ownerType': 'user', 'owner': 'owner', 'number': 7, 'id': 'P_1'}}
        with mock.patch('tools.council_delivery.load_delivery_config', return_value=config), \
                mock.patch('tools.council_project_credentials.preview', return_value={'action': 'project-pat-preview', 'role': 'project-read'}):
            result = app.main(['project-pat-preview', '--repository', 'owner/name', '--path', '/tmp/clone', '--role', 'project-read'])
        self.assertEqual(result, 0)
        output = io.StringIO()
        with mock.patch('tools.council_delivery.load_delivery_config', return_value=config), \
                mock.patch('tools.council_project_credentials.accept', return_value={'action': 'project-pat-accepted', 'role': 'project-write'}) as accept, \
                mock.patch('tools.council_github_app.getpass.getpass', return_value='secret-classic-token'), contextlib.redirect_stdout(output):
            result = app.main(['project-pat-accept', '--repository', 'owner/name', '--path', '/tmp/clone', '--role', 'project-write', '--expires-at', '2027-01-01T00:00:00Z', '--apply'])
        self.assertEqual(result, 0)
        accept.assert_called_once_with('project-write', 'secret-classic-token', '2027-01-01T00:00:00Z', config)
        self.assertNotIn('secret-classic-token', output.getvalue())
        with mock.patch.object(app, 'dispatch') as dispatch:
            with self.assertRaises(argparse.ArgumentError):
                app.parse_command(['project-pat-accept', '--repository', 'owner/name', '--path', '/tmp/clone', '--role', 'project-write', '--expires-at', '2027-01-01T00:00:00Z'])
            dispatch.assert_not_called()

    def test_invalid_or_unconfirmed_commands_fail_before_dispatch(self):
        for arguments in (
            ['preview', '--repository', 'owner/name', '--unknown'],
            ['preview', '--repository', 'owner/name', '--repository', 'owner/name'],
            ['preview', '--repository', 'owner/name?unexpected'],
            ['register', '--repository', 'owner/name'],
            ['adopt', '--repository', 'owner/name', '--apply'],
            ['activate', '--repository', 'owner/name', '--apply'],
        ):
            with self.subTest(arguments=arguments), mock.patch.object(app, 'dispatch') as dispatch:
                with self.assertRaises(argparse.ArgumentError):
                    app.parse_command(arguments)
                dispatch.assert_not_called()


class KeyCustodyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        self.root = pathlib.Path(self.temporary.name) / 'key-store'
        self.source = pathlib.Path(self.temporary.name) / 'source.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(self.source)], check=True, capture_output=True)
        self.key = self.source.read_bytes()

    def test_key_store_and_openssl_jwt_round_trip(self):
        path = app.store_private_key(self.root, '12345', self.key)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        token = app.sign_jwt(self.root, '12345', now=1700000000)
        encoded_header, encoded_payload, encoded_signature = token.split('.')
        decode = lambda value: base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
        self.assertEqual(json.loads(decode(encoded_header)), {'alg': 'RS256', 'typ': 'JWT'})
        self.assertEqual(json.loads(decode(encoded_payload)), {'iat': 1699999940, 'exp': 1700000600, 'iss': '12345'})
        public = pathlib.Path(self.temporary.name) / 'public.pem'
        subprocess.run(['openssl', 'pkey', '-in', str(path), '-pubout', '-out', str(public)], check=True, capture_output=True)
        signature = pathlib.Path(self.temporary.name) / 'signature.bin'
        signature.write_bytes(decode(encoded_signature))
        verified = subprocess.run([
            'openssl', 'dgst', '-sha256', '-verify', str(public), '-signature', str(signature),
        ], input=f'{encoded_header}.{encoded_payload}'.encode(), capture_output=True)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertNotIn(self.key[:40], token.encode())

    def test_unsafe_key_permissions_and_symlinks_fail_before_signing(self):
        path = app.store_private_key(self.root, '12345', self.key)
        path.chmod(0o644)
        with mock.patch('tools.council_github_app.subprocess.run') as run:
            with self.assertRaises(app.AppError):
                app.sign_jwt(self.root, '12345', now=1700000000)
            run.assert_not_called()
        path.chmod(0o600)
        path.unlink()
        path.parent.rmdir()
        external = pathlib.Path(self.temporary.name) / 'external'
        external.mkdir()
        external.joinpath('private-key.pem').write_bytes(self.key)
        external.joinpath('private-key.pem').chmod(0o600)
        path.parent.symlink_to(external, target_is_directory=True)
        with mock.patch('tools.council_github_app.subprocess.run') as run:
            with self.assertRaises(app.AppError):
                app.sign_jwt(self.root, '12345', now=1700000000)
            run.assert_not_called()

    def test_symlinked_key_ancestry_is_refused(self):
        external = pathlib.Path(self.temporary.name) / 'external'
        external.mkdir()
        linked = pathlib.Path.home() / 'linked-keys'
        linked.symlink_to(external, target_is_directory=True)
        with self.assertRaises(app.AppError):
            app.sign_jwt(linked / 'keys', '12345', now=1700000000)

    def test_invalid_key_and_openssl_errors_are_sanitized(self):
        with self.assertRaises(app.AppError):
            app.store_private_key(self.root, '12345', b'not a private key')
        app.store_private_key(self.root, '12345', self.key)
        failure = subprocess.CalledProcessError(1, ['openssl'], stderr=b'key material must not escape')
        calls = []
        def failing_runner(command, **kwargs):
            calls.append((command, kwargs))
            raise failure
        with self.assertRaises(app.AppError) as caught:
            app.sign_jwt(self.root, '12345', now=1700000000, runner=failing_runner)
        self.assertNotIn('must not escape', str(caught.exception))
        self.assertNotIn(self.key[:40], str(calls[0][0]).encode())
        self.assertEqual(calls[0][1]['timeout'], 10)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        self.root = pathlib.Path(self.temporary.name) / 'journals'
        self.identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242,
        }

    def journal(self):
        return app.new_app_journal(self.identity)

    def test_journal_round_trip_order_compaction_and_identity_conflicts(self):
        record = self.journal()
        self.assertEqual(record['phase'], 'validated')
        app.write_app_journal(self.root, record)
        loaded = app.load_app_journal(self.root, record['journalKey'])
        self.assertEqual(loaded, record)
        path = self.root / f"{record['journalKey']}.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(app.AppError):
            app.advance_app_journal(record, 'complete')
        app.advance_app_journal(record, 'app-registered', {'installation': {'id': 100}})
        with self.assertRaises(app.AppError):
            app.advance_app_journal(record, 'app-registered', {'installation': {'id': 101}})
        for _ in range(110):
            app.advance_app_journal(record, 'app-registered')
        app.write_app_journal(self.root, record)
        self.assertEqual(len(record['transitions']), 1)
        self.assertEqual(record['accepted']['installation']['id'], 100)

    def test_secret_fields_and_oversized_journals_fail_without_writing(self):
        record = self.journal()
        record['accepted']['nested'] = {'accessToken': 'must-not-escape'}
        with self.assertRaises(app.AppError) as caught:
            app.write_app_journal(self.root, record)
        self.assertNotIn('must-not-escape', str(caught.exception))
        self.assertFalse(list(self.root.glob('*.json')))
        record = self.journal()
        record['accepted']['large'] = 'x' * 70000
        with self.assertRaises(app.AppError):
            app.write_app_journal(self.root, record)
        self.assertFalse(list(self.root.glob('*.json')))

    def test_same_repository_locks_serialize_different_app_operations(self):
        first_entered = threading.Event()
        release_first = threading.Event()
        second_started = threading.Event()
        second_acquired = threading.Event()
        def first():
            with app.app_locks(self.root, '100', 'owner/name'):
                first_entered.set()
                release_first.wait(5)
        def second():
            second_started.set()
            with app.app_locks(self.root, '200', 'OWNER/name'):
                second_acquired.set()
        first_thread = threading.Thread(target=first)
        second_thread = threading.Thread(target=second)
        first_thread.start()
        self.assertTrue(first_entered.wait(2))
        second_thread.start()
        self.assertTrue(second_started.wait(2))
        self.assertFalse(second_acquired.wait(0.1))
        release_first.set()
        self.assertTrue(second_acquired.wait(2))
        first_thread.join(2)
        second_thread.join(2)
        self.assertFalse(first_thread.is_alive() or second_thread.is_alive())


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        root = pathlib.Path(self.temporary.name)
        self.keys = root / 'keys'
        self.journals = root / 'journals'
        self.state = root / 'pending'
        self.source = root / 'source.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(self.source)], check=True, capture_output=True)
        self.source.chmod(0o600)
        self.remote = {
            'id': 12345, 'slug': 'ai-council-test', 'name': 'AI Council', 'public': None,
            'owner': {'login': 'owner', 'type': 'User'},
            'permissions': dict(app.APP_PERMISSIONS),
        }

    def transport(self, method, path, payload=None, credential=None):
        if path == '/app-manifests/code/conversions':
            return {**self.remote, 'pem': self.source.read_text()}
        if path == '/app':
            self.assertEqual(method, 'GET')
            self.assertTrue(credential)
            return self.remote
        if path == '/repos/owner/name':
            self.assertEqual(method, 'GET')
            self.assertIsNone(credential)
            return {'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}
        if path == '/apps/ai-council-test':
            self.assertEqual(method, 'GET')
            self.assertIsNone(credential)
            raise app.AppNotFound()
        raise AssertionError(path)

    def test_manifest_states_are_unique_private_and_inactive(self):
        first = app.preview(app.parse_command(['preview', '--repository', 'owner/name']))
        second = app.preview(app.parse_command(['preview', '--repository', 'owner/name']))
        self.assertNotEqual(first['state'], second['state'])
        self.assertNotIn('state', first['manifest'])
        self.assertFalse(first['manifest']['public'])
        self.assertFalse(first['manifest']['hook_attributes']['active'])

    def test_preview_expiration_matches_github_one_hour_window(self):
        arguments = app.parse_command(['preview', '--repository', 'owner/name'])
        preview = app.preview(arguments)
        preview['state'] = '0123456789abcdef0123456789abcdef'
        app.store_manifest_preview_result(preview, self.state, now=1700000000)
        record = app.load_manifest_preview(self.state, 'owner/name', 'AI Council', preview['state'], now=1700003599)
        self.assertEqual(record['state'], preview['state'])
        with self.assertRaises(app.AppError):
            app.load_manifest_preview(self.state, 'owner/name', 'AI Council', preview['state'], now=1700003601)

    def test_registration_stores_key_and_journal_without_secrets(self):
        arguments = app.parse_command(['preview', '--repository', 'owner/name'])
        preview = app.preview(arguments)
        preview['state'] = '0123456789abcdef0123456789abcdef'
        app.store_manifest_preview_result(preview, self.state)
        result = app.register_app('owner/name', 'AI Council', '0123456789abcdef0123456789abcdef', 'code', self.keys, self.journals, self.transport, state_root=self.state)
        self.assertEqual(result['appId'], '12345')
        key = app.verified_private_key(self.keys, '12345')
        self.assertEqual(key.read_bytes(), self.source.read_bytes())
        record = app.load_app_journal(self.journals, app.app_journal_key(result['identity']))
        self.assertEqual(record['phase'], 'app-registered')
        serialized = json.dumps({'result': result, 'journal': record})
        self.assertNotIn('PRIVATE KEY', serialized)
        self.assertNotIn('0123456789abcdef0123456789abcdef', serialized)
        self.assertNotIn('conversion', serialized.lower())

    def test_adoption_verifies_exact_app_before_storing_key(self):
        result = app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, self.keys, self.journals, self.transport)
        self.assertEqual(result['identity']['repositoryId'], 'R_test')
        self.assertTrue(app.verified_private_key(self.keys, '12345').exists())
        for change in ({'id': 999}, {'permissions': {**self.remote['permissions'], 'administration': 'write'}}):
            remote = {**self.remote, **change}
            with self.assertRaises(app.AppError):
                app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, self.keys, self.journals, lambda *args: remote)

    def test_private_app_visibility_requires_explicit_github_value(self):
        repository_data = {'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}
        for visibility in (False, None):
            remote = {**self.remote, 'public': visibility}
            self.assertEqual(app.verified_app_identity(remote, 'owner/name', repository_data)['appId'], '12345')
        missing = {name: value for name, value in self.remote.items() if name != 'public'}
        with self.assertRaises(app.AppError):
            app.verified_app_identity(missing, 'owner/name', repository_data)
        original = self.remote
        for index, change in enumerate(({'public': True}, {'public': 'false'}, {'public': 0}, {'public': 1}, {'public': []}, {'public': {}})):
            with self.subTest(change=change):
                remote = {**original, **change}
                self.remote = remote
                keys = pathlib.Path(self.temporary.name) / f'visibility-keys-{index}'
                journals = pathlib.Path(self.temporary.name) / f'visibility-journals-{index}'
                with self.assertRaises(app.AppError):
                    app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, keys, journals, self.transport)
                self.assertFalse((keys / '12345' / 'private-key.pem').exists())
        self.remote = original

    def test_adoption_requires_independent_private_visibility_evidence(self):
        self.remote.pop('public')
        result = app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, self.keys, self.journals, self.transport)
        self.assertEqual(result['appId'], '12345')
        for visibility in ('missing', None):
            with self.subTest(visibility=visibility):
                remote = dict(self.remote)
                if visibility is not None:
                    remote['public'] = visibility
                self.remote = remote
                def public_transport(method, path, payload=None, credential=None):
                    if path == '/apps/ai-council-test':
                        self.assertEqual(method, 'GET')
                        self.assertIsNone(credential)
                        return remote
                    return self.transport(method, path, payload, credential)
                keys = pathlib.Path(self.temporary.name) / f'public-keys-{visibility}'
                journals = pathlib.Path(self.temporary.name) / f'public-journals-{visibility}'
                with self.assertRaises(app.AppError):
                    app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, keys, journals, public_transport)
                self.assertFalse((keys / '12345' / 'private-key.pem').exists())
        def unavailable_transport(method, path, payload=None, credential=None):
            if path == '/apps/ai-council-test':
                raise app.AppError('visibility outcome is uncertain')
            return self.transport(method, path, payload, credential)
        self.remote.pop('public', None)
        keys = pathlib.Path(self.temporary.name) / 'unavailable-keys'
        journals = pathlib.Path(self.temporary.name) / 'unavailable-journals'
        with self.assertRaises(app.AppError) as caught:
            app.adopt_app('owner/name', '12345', 'ai-council-test', self.source, keys, journals, unavailable_transport)
        self.assertEqual(str(caught.exception), 'visibility outcome is uncertain')

    def test_register_dispatch_uses_hidden_code_and_never_prints_it(self):
        arguments = app.parse_command(['register', '--repository', 'owner/name', '--state', '0123456789abcdef0123456789abcdef', '--apply'])
        output = io.StringIO()
        with mock.patch('tools.council_github_app.getpass.getpass', return_value='transient-code') as secret_input, mock.patch('tools.council_github_app.register_app', return_value={'action': 'registered', 'appId': '12345'}) as register, contextlib.redirect_stdout(output):
            self.assertEqual(app.main(['register', '--repository', 'owner/name', '--state', '0123456789abcdef0123456789abcdef', '--apply']), 0)
        register.assert_called_once()
        self.assertEqual(register.call_args.args[3], 'transient-code')
        secret_input.assert_called_once()
        self.assertNotIn('transient-code', output.getvalue())
        self.assertNotIn('transient-code', arguments.__repr__())


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        root = pathlib.Path(self.temporary.name)
        self.keys = root / 'keys'
        self.journals = root / 'journals'
        source = root / 'source.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(source)], check=True, capture_output=True)
        app.store_private_key(self.keys, '12345', source.read_bytes())
        self.identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242,
        }
        record = app.new_app_journal(self.identity)
        app.advance_app_journal(record, 'app-registered')
        app.write_app_journal(self.journals, record)
        self.installation = {
            'id': 777, 'app_id': 12345, 'repository_selection': 'selected',
            'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
        }
        self.repositories = {
            'repository_selection': 'selected', 'total_count': 1,
            'repositories': [{'id': 4242, 'node_id': 'R_test', 'name': 'name', 'full_name': 'owner/name'}],
        }
        self.token_repository_selection = 'selected'

    def transport(self, method, path, payload=None, credential=None):
        self.last_credential = credential
        if path == '/app/installations/777':
            return self.installation
        if path == '/app/installations/777/access_tokens':
            self.assertNotIn('repository_ids', payload)
            return {
                'token': 'ghs_verification_test',
                'expires_at': (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).isoformat().replace('+00:00', 'Z'),
                'permissions': payload['permissions'],
                'repository_selection': self.token_repository_selection,
            }
        if path == '/installation/repositories':
            self.assertTrue(credential.startswith('ghs_'))
            return self.repositories
        raise AssertionError(path)

    def test_installation_verification_and_doctor_are_exact_and_sanitized(self):
        result = app.verify_installation(self.identity, '777', self.keys, self.journals, self.transport, now=1700000000)
        self.assertEqual(result['installationId'], 777)
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        self.assertEqual(record['phase'], 'installation-verified')
        self.assertEqual(record['accepted']['installation']['id'], 777)
        self.assertNotIn('token', json.dumps(record).lower())
        doctor = app.doctor_app('owner/name', self.keys, self.journals, self.transport)
        self.assertEqual(doctor['status'], 'verified')
        self.assertTrue(doctor['keyReady'])
        self.assertNotIn('token', json.dumps(doctor).lower())
        self.assertNotIn('PRIVATE KEY', json.dumps(doctor))

    def test_installation_wide_token_requires_selected_repository_scope(self):
        self.token_repository_selection = 'all'
        with self.assertRaises(app.AppError):
            app.verify_installation(self.identity, '777', self.keys, self.journals, self.transport, now=1700000000)

    def test_user_installation_requires_exact_repository_permission_ceiling(self):
        repository_permissions = {name: value for name, value in app.APP_PERMISSIONS.items() if name != 'organization_projects'}
        self.installation['account']['type'] = 'User'
        self.installation['permissions'] = dict(repository_permissions)
        result = app.verify_installation(self.identity, '777', self.keys, self.journals, self.transport, now=1700000000)
        self.assertEqual(result['permissions'], repository_permissions)
        self.installation['permissions'].pop('contents')
        with self.assertRaises(app.AppError):
            app.verify_installation(self.identity, '777', self.keys, self.journals, self.transport, now=1700000000)

    def test_wrong_installation_repository_or_permissions_fail_closed(self):
        original = json.dumps(self.identity, sort_keys=True)
        for installation, repositories in (
            ({**self.installation, 'id': 778}, self.repositories),
            ({**self.installation, 'app_id': 999}, self.repositories),
            ({**self.installation, 'repository_selection': 'all'}, self.repositories),
            ({**self.installation, 'permissions': {**self.installation['permissions'], 'administration': 'write'}}, self.repositories),
            (self.installation, {**self.repositories, 'repositories': []}),
            (self.installation, {**self.repositories, 'repositories': [*self.repositories['repositories'], {'id': 'other', 'node_id': 'other', 'full_name': 'owner/other'}]}),
        ):
            with self.subTest(installation=installation, repositories=repositories):
                def transport(method, path, payload=None, credential=None):
                    if path == '/app/installations/777':
                        return installation
                    if path == '/installation/repositories':
                        return repositories
                    return self.transport(method, path, payload, credential)
                with self.assertRaises(app.AppError) as caught:
                    app.verify_installation(self.identity, '777', self.keys, self.journals, transport, now=1700000000)
                self.assertEqual(str(caught.exception), 'GitHub App installation identity, repository, or permissions are invalid')
        self.assertEqual(json.dumps(self.identity, sort_keys=True), original)


class TokenBrokerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        root = pathlib.Path(self.temporary.name)
        self.keys = root / 'keys'
        self.journals = root / 'journals'
        source = root / 'source.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(source)], check=True, capture_output=True)
        app.store_private_key(self.keys, '12345', source.read_bytes())
        self.identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242, 'repositoryNumericId': 4242,
        }
        record = app.new_app_journal(self.identity)
        app.advance_app_journal(record, 'app-registered')
        app.advance_app_journal(record, 'installation-verified', {'installation': {
            'id': 777, 'appId': '12345', 'repositoryId': 'R_test', 'permissions': dict(app.APP_PERMISSIONS),
        }})
        app.write_app_journal(self.journals, record)
        self.installation = {
            'id': 777, 'app_id': 12345, 'repository_selection': 'selected',
            'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
        }
        self.repositories = {
            'repository_selection': 'selected', 'total_count': 1,
            'repositories': [{'id': 4242, 'node_id': 'R_test', 'name': 'name', 'full_name': 'owner/name'}],
        }
        self.token_requests = []
        self.valid_expiry = datetime.datetime.fromtimestamp(1765600000 + 3600, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')
        self.near_expiry = datetime.datetime.fromtimestamp(1765600000 + 60, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')

    def transport(self, method, path, payload=None, credential=None):
        if path == '/app/installations/777' and method == 'GET':
            return self.installation
        if path == '/installation/repositories':
            return self.repositories
        if path == '/app/installations/777/access_tokens':
            self.token_requests.append(payload)
            return {
                'token': 'ghs_abcdefghijklmnopqrstuvwxyz',
                'expires_at': self.valid_expiry,
                'permissions': payload['permissions'],
                'repository_selection': 'selected',
                'repositories': self.repositories['repositories'],
            }
        raise AssertionError(path)

    def test_closed_operation_maps_and_token_scope_are_exact(self):
        expected = {
            'issue-read': {'metadata': 'read', 'contents': 'read', 'issues': 'read'},
            'issue-write': {'metadata': 'read', 'contents': 'read', 'issues': 'write'},
            'delivery-read': {'metadata': 'read', 'contents': 'read', 'organization_projects': 'read'},
            'publication-read': {'metadata': 'read', 'contents': 'read', 'issues': 'read', 'organization_projects': 'read'},
            'publication-write': {'metadata': 'read', 'contents': 'read', 'issues': 'write', 'organization_projects': 'write'},
            'pr-read': {'metadata': 'read', 'contents': 'read', 'pull_requests': 'read', 'checks': 'read', 'actions': 'read'},
            'pr-write': {'metadata': 'read', 'contents': 'write', 'pull_requests': 'write', 'checks': 'read', 'actions': 'read'},
            'activation-write': {'metadata': 'read', 'contents': 'write', 'pull_requests': 'write'},
        }
        for operation, permissions in expected.items():
            with self.subTest(operation=operation):
                credential = app.issue_credential('owner/name', operation, self.keys, self.journals, self.transport, now=1765600000)
                self.assertEqual(credential['value'], 'ghs_abcdefghijklmnopqrstuvwxyz')
                self.assertEqual(credential['operation'], operation)
                self.assertEqual(credential['source'], 'github-app')
                self.assertEqual(self.token_requests[-1], {'repository_ids': [4242], 'permissions': permissions})
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        self.assertNotIn('ghs_', json.dumps(record))
        with self.assertRaises(app.AppError):
            app.issue_credential('owner/name', 'unknown', self.keys, self.journals, self.transport, now=1765600000)
        with mock.patch.object(app, 'api_request') as external:
            with self.assertRaises(app.AppError):
                app.issue_credential('owner/other', 'delivery-read', self.keys, self.journals, now=1765600000)
            external.assert_not_called()

    def test_publication_repository_only_excludes_project_grants(self):
        app.issue_credential(
            'owner/name', 'publication-write', self.keys, self.journals, self.transport,
            now=1765600000, repository_only=True,
        )
        self.assertEqual(self.token_requests[-1], {
            'repository_ids': [4242],
            'permissions': {'metadata': 'read', 'contents': 'read', 'issues': 'write'},
        })
        with self.assertRaises(app.AppError):
            app.issue_credential(
                'owner/name', 'issue-write', self.keys, self.journals, self.transport,
                now=1765600000, repository_only=True,
            )

    def test_invalid_token_expiry_scope_and_revocation_fail_without_retry(self):
        variants = (
            {'token': 'not-an-installation-token'},
            {'expires_at': self.near_expiry},
            {'permissions': {'administration': 'write'}},
            {'repositories': []},
            {'token': None},
        )
        for change in variants:
            with self.subTest(change=change):
                calls = []
                def invalid_transport(method, path, payload=None, credential=None):
                    if path == '/app/installations/777/access_tokens':
                        calls.append(path)
                        return {
                            'token': 'ghs_abcdefghijklmnopqrstuvwxyz',
                            'expires_at': self.valid_expiry,
                            'permissions': payload['permissions'],
                            'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
                            **change,
                        }
                    return self.transport(method, path, payload, credential)
                with self.assertRaises(app.AppError):
                    app.issue_credential('owner/name', 'delivery-read', self.keys, self.journals, invalid_transport, now=1765600000)
                self.assertEqual(len(calls), 1)


class LifecycleAndPATTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        root = pathlib.Path(self.temporary.name)
        self.keys = root / 'keys'
        self.journals = root / 'journals'
        self.credentials = root / 'credentials'
        self.identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242,
        }
        self.old_key = root / 'old.pem'
        self.new_key = root / 'new.pem'
        for path in (self.old_key, self.new_key):
            subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(path)], check=True, capture_output=True)
            path.chmod(0o600)
        app.store_private_key(self.keys, '12345', self.old_key.read_bytes())
        record = app.new_app_journal(self.identity)
        app.advance_app_journal(record, 'app-registered')
        app.advance_app_journal(record, 'installation-verified', {'installation': {
            'id': 777, 'appId': '12345', 'repositoryId': 'R_test', 'permissions': dict(app.APP_PERMISSIONS),
        }})
        app.write_app_journal(self.journals, record)
        self.now = 1765600000
        self.deleted = False
        self.expiry = datetime.datetime.fromtimestamp(self.now + 30 * 86400, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')

    def remote_app(self):
        return {
            'id': 12345, 'slug': 'ai-council-test', 'name': 'AI Council', 'public': None,
            'owner': {'login': 'owner', 'type': 'User'}, 'permissions': dict(app.APP_PERMISSIONS),
        }

    def installation_transport(self, method, path, payload=None, credential=None):
        if path == '/app/installations/777' and method == 'GET' and self.deleted:
            raise app.AppNotFound()
        if path == '/app/installations/777' and method == 'GET':
            return {
                'id': 777, 'app_id': 12345, 'repository_selection': 'selected',
                'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
            }
        if path == '/app/installations/777' and method == 'DELETE':
            self.deleted = True
            return {}
        if path == '/app/installations/777/access_tokens':
            return {
                'token': 'ghs_lifecycle_test',
                'expires_at': datetime.datetime.fromtimestamp(self.now + 3600, datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
                'permissions': payload['permissions'],
                'repository_selection': 'selected',
                'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
            }
        if path == '/installation/repositories':
            return {
                'repository_selection': 'selected', 'total_count': 1,
                'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
            }
        if path == '/app':
            self.assertEqual(method, 'GET')
            self.assertTrue(credential)
            return self.remote_app()
        if path == '/apps/ai-council-test':
            self.assertEqual(method, 'GET')
            self.assertIsNone(credential)
            raise app.AppNotFound()
        raise AssertionError(path)

    def test_rotation_verifies_replacement_and_preserves_old_key_on_failure(self):
        result = app.rotate_key('owner/name', self.new_key, self.keys, self.journals, self.installation_transport, now=self.now)
        self.assertEqual(result['status'], 'replacement-verified')
        self.assertEqual(result['revocation'], 'required-explicit')
        self.assertEqual(app.verified_private_key(self.keys, '12345').read_bytes(), self.new_key.read_bytes())
        app.store_private_key(self.keys, '12345', self.old_key.read_bytes())
        def rejected(method, path, payload=None, credential=None):
            if path == '/app':
                return {**self.remote_app(), 'id': 999}
            return self.installation_transport(method, path, payload, credential)
        with self.assertRaises(app.AppError):
            app.rotate_key('owner/name', self.new_key, self.keys, self.journals, rejected, now=self.now)
        self.assertEqual(app.verified_private_key(self.keys, '12345').read_bytes(), self.old_key.read_bytes())

    def test_rotation_rejects_malformed_app_response_and_preserves_old_key(self):
        def rejected(method, path, payload=None, credential=None):
            if path == '/app':
                return []
            return self.installation_transport(method, path, payload, credential)
        with self.assertRaises(app.AppError):
            app.rotate_key('owner/name', self.new_key, self.keys, self.journals, rejected, now=self.now)
        self.assertEqual(app.verified_private_key(self.keys, '12345').read_bytes(), self.old_key.read_bytes())

    def test_revoke_and_reinstall_reconcile_exact_identity(self):
        revoked = app.revoke_installation('owner/name', self.keys, self.journals, self.installation_transport, now=self.now)
        self.assertEqual(revoked['status'], 'revoked')
        def reinstalled(method, path, payload=None, credential=None):
            if path == '/app/installations/888':
                return {
                    'id': 888, 'app_id': 12345, 'repository_selection': 'selected',
                    'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
                }
            if path == '/app/installations/888/access_tokens':
                return self.installation_transport(method, '/app/installations/777/access_tokens', payload, credential)
            return self.installation_transport(method, path, payload, credential)
        result = app.reinstall_installation('owner/name', '12345', '888', self.keys, self.journals, reinstalled, now=self.now)
        self.assertEqual(result['installationId'], 888)
        self.assertEqual(app.load_app_journal(self.journals, app.app_journal_key(self.identity))['status'], 'running')

    def test_lost_revoke_response_reconciles_verified_absence(self):
        deleted = []
        def transport(method, path, payload=None, credential=None):
            if path == '/app/installations/777' and method == 'DELETE':
                deleted.append(True)
                raise app.AppError('response lost')
            if path == '/app/installations/777' and deleted:
                raise app.AppNotFound()
            return self.installation_transport(method, path, payload, credential)
        result = app.revoke_installation('owner/name', self.keys, self.journals, transport, now=self.now)
        self.assertEqual(result['status'], 'revoked')
        self.assertEqual(app.load_app_journal(self.journals, app.app_journal_key(self.identity))['status'], 'revoked')

    def test_token_404_does_not_prove_installation_revocation(self):
        def transport(method, path, payload=None, credential=None):
            if path == '/app/installations/777/access_tokens':
                raise app.AppNotFound()
            return self.installation_transport(method, path, payload, credential)
        with self.assertRaises(app.AppError):
            app.revoke_installation('owner/name', self.keys, self.journals, transport, now=self.now)
        self.assertEqual(app.load_app_journal(self.journals, app.app_journal_key(self.identity))['status'], 'running')

    def test_pat_preview_and_acceptance_require_positive_scope_evidence(self):
        preview = app.pat_preview('owner/name')
        self.assertEqual(preview['expirationDays'], 30)
        self.assertEqual(preview['maximumExpirationDays'], 90)
        token = 'github_pat_' + 'a' * 30
        def verifier(value, repository_name, role, expires_at):
            self.assertEqual(value, token)
            return {
                'fineGrained': True, 'repositoryIds': [4242], 'expiresAt': expires_at,
                'permissions': dict(app.PAT_READ_PERMISSIONS if role == 'read' else app.OPERATION_PERMISSIONS['publication-write']),
            }
        result = app.accept_pat('owner/name', 'read', self.expiry, token, self.credentials, self.journals, verifier, now=self.now)
        self.assertEqual(result['status'], 'accepted')
        self.assertNotIn('token', json.dumps(result).lower())
        path = self.credentials / 'github-read-token'
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.read_text().strip(), token)
        for bad_token, evidence, expires in (
            ('ghp_' + 'a' * 30, verifier, self.expiry),
            (token, None, self.expiry),
            (token, verifier, '2020-01-01T00:00:00Z'),
        ):
            with self.subTest(bad_token=bad_token[:12], evidence=evidence is not None, expires=expires):
                with self.assertRaises(app.AppError):
                    app.accept_pat('owner/name', 'write', expires, bad_token, self.credentials, self.journals, evidence, now=self.now)
                self.assertFalse((self.credentials / 'github-write-token').exists())


class SecurityRegressionTests(unittest.TestCase):
    def test_github_wire_permissions_use_read_or_write(self):
        self.assertIn('write', app.APP_PERMISSIONS.values())
        for permissions in (app.APP_PERMISSIONS, *app.OPERATION_PERMISSIONS.values()):
            self.assertNotIn('read/write', permissions.values())

    def test_rest_pr_states_are_normalized_and_closed_unmerged_conflicts(self):
        identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242,
        }
        record = app.new_app_journal(identity)
        record['accepted']['installation'] = {'id': 777}
        record['accepted']['activation'] = {'number': 1, 'head': 'a' * 40}
        pr = {
            'number': 1, 'html_url': 'https://github.com/owner/name/pull/1',
            'title': app.activation_markers(None, identity, 777)['title'],
            'body': app.activation_markers(None, identity, 777)['body'],
            'head': {'ref': app.activation_markers(None, identity, 777)['branch'], 'sha': 'a' * 40},
            'base': {'ref': 'main'}, 'state': 'open', 'merged_at': None,
        }
        self.assertEqual(app.validate_activation_pr(record, pr)['state'], 'OPEN')
        merged = {**pr, 'state': 'closed', 'merged_at': '2025-12-13T00:00:00Z'}
        self.assertEqual(app.validate_activation_pr(record, merged)['state'], 'MERGED')
        with self.assertRaises(app.AppError):
            app.validate_activation_pr(record, {**pr, 'state': 'closed'})


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        isolate_home(self)
        root = pathlib.Path(self.temporary.name)
        self.keys = root / 'keys'
        self.journals = root / 'journals'
        source = root / 'source.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048', '-out', str(source)], check=True, capture_output=True)
        app.store_private_key(self.keys, '12345', source.read_bytes())
        self.identity = {
            'appId': '12345', 'slug': 'ai-council-test', 'owner': 'owner',
            'repository': 'owner/name', 'repositoryId': 'R_test', 'repositoryNumericId': 4242,
        }
        record = app.new_app_journal(self.identity)
        app.advance_app_journal(record, 'app-registered')
        app.advance_app_journal(record, 'installation-verified', {'installation': {
            'id': 777, 'appId': '12345', 'repositoryId': 'R_test', 'permissions': dict(app.APP_PERMISSIONS),
        }})
        app.write_app_journal(self.journals, record)
        self.bare = root / 'remote.git'
        self.clone = root / 'clone'
        self.clone.mkdir()
        subprocess.run(['git', 'init', '--bare', '-q', str(self.bare)], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'init', '-q', '-b', 'main'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'config', 'user.email', 'test@example.invalid'], check=True)
        config_path = self.clone / '.ai/council/project.json'
        config_path.parent.mkdir(parents=True)
        delivery = base_config()
        delivery['repository'] = 'owner/name'
        delivery['authStatus'] = 'pending-app'
        config_path.write_text(json.dumps({'delivery': delivery}, indent=2) + '\n')
        subprocess.run(['git', '-C', str(self.clone), 'add', '.ai/council/project.json'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'commit', '-q', '-m', 'Initial'], check=True)
        self.base = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
        self.remote = 'https://github.com/owner/name.git'
        subprocess.run(['git', '-C', str(self.clone), 'remote', 'add', 'origin', self.remote], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'push', '-q', '-u', str(self.bare), 'main'], check=True)
        real_run = subprocess.run
        def push_runner(arguments, **kwargs):
            if 'push' in arguments:
                self.assertTrue(pathlib.Path(kwargs['env']['GH_CONFIG_DIR']).is_dir())
            arguments = [str(self.bare) if value == self.remote else value for value in arguments]
            return real_run(arguments, **kwargs)
        self.push_runner = push_runner
        patcher = mock.patch('tools.council_github_app.subprocess.run', side_effect=push_runner)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = 1765600000
        self.expiry = datetime.datetime.fromtimestamp(self.now + 3600, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')
        self.pr = None
        self.lost_pr = False

    def transport(self, method, path, payload=None, credential=None):
        if credential is not None:
            self.assertIsInstance(credential, str)
        if path == '/app/installations/777' and method == 'GET':
            return {
                'id': 777, 'app_id': 12345, 'repository_selection': 'selected',
                'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
            }
        if path == '/installation/repositories':
            return {
                'repository_selection': 'selected', 'total_count': 1,
                'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
            }
        if path == '/app/installations/777/access_tokens':
            return {
                'token': 'ghs_activation_test',
                'expires_at': (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).isoformat().replace('+00:00', 'Z'),
                'permissions': payload['permissions'],
                'repository_selection': 'selected',
                'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
            }
        if path == '/repos/owner/name/git/ref/heads/main':
            return {'object': {'sha': self.base}}
        branch = app.activation_markers(self.journals, self.identity)['branch']
        if path == f'/repos/owner/name/git/ref/heads/{branch}':
            try:
                head = subprocess.check_output(['git', '--git-dir', str(self.bare), 'rev-parse', f'refs/heads/{branch}'], text=True, stderr=subprocess.DEVNULL).strip()
                return {'object': {'sha': head}}
            except subprocess.CalledProcessError:
                raise app.AppNotFound()
        if path == '/repos/owner/name/pulls' and method == 'POST':
            head = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
            self.pr = {
                'number': 1, 'html_url': 'https://github.com/owner/name/pull/1',
                'title': payload['title'], 'body': payload['body'], 'state': 'open',
                'head': {'ref': payload['head'], 'sha': head}, 'base': {'ref': payload['base']},
                'merged_at': None, 'merge_commit_sha': None,
            }
            if self.lost_pr:
                raise app.AppError('lost response')
            return self.pr
        if path.startswith('/repos/owner/name/pulls?') and method == 'GET':
            return [self.pr] if self.pr else []
        if path == '/repos/owner/name/pulls/1' and method == 'GET':
            return self.pr
        if path == '/graphql' and method == 'POST':
            self.assertEqual(payload['variables'], {'owner': 'owner', 'name': 'name', 'number': 1})
            return {'data': {'repository': {'pullRequest': {
                'state': 'MERGED', 'mergedAt': self.pr['merged_at'],
                'mergeCommit': {'oid': 'c' * 40}, 'headRefOid': self.pr['head']['sha'], 'baseRefName': 'main',
            }}}}
        raise AssertionError((method, path))

    def test_activation_uses_project_pat_prechecks_when_available(self):
        operations = []
        def tracking(method, path, payload=None, credential=None):
            if path == '/app/installations/777/access_tokens':
                operations.append(next((name for name, permissions in app.OPERATION_PERMISSIONS.items() if permissions == payload['permissions']), 'installation-verify'))
            return self.transport(method, path, payload, credential)
        with mock.patch('tools.council_project_credentials.available', return_value=True), \
                mock.patch('tools.council_project_credentials.load', side_effect=[
                    {'value': 'project-read-token'}, {'value': 'project-write-token'},
                ]) as project_load, mock.patch('tools.council_github.check', return_value=[]) as check:
            result = app.activate_app('owner/name', self.clone, self.keys, self.journals, tracking, now=self.now)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(project_load.call_count, 2)
        check.assert_called_once()
        self.assertNotIn('delivery-read', operations)
        self.assertNotIn('publication-read', operations)
        self.assertNotIn('publication-write', operations)
        self.assertIn('issue-read', operations)
        self.assertIn('issue-write', operations)

    def test_activation_creates_one_pr_recovers_and_requires_verified_merge(self):
        self.lost_pr = True
        result = app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['pr']['number'], 1)
        self.assertEqual(self.pr['state'], 'open')
        branch = app.activation_markers(self.journals, self.identity)['branch']
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.clone), 'branch', '--show-current'], text=True).strip(), branch)
        head = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD^'], text=True).strip(), self.base)
        model = json.loads((self.clone / '.ai/council/project.json').read_text())
        self.assertEqual(model['delivery']['authStatus'], 'app-ready')
        self.assertNotIn('ghs_', json.dumps(model))
        remote_main = subprocess.check_output(['git', '-C', str(self.clone), 'show', 'main:.ai/council/project.json'], text=True)
        self.assertIn('pending-app', remote_main)
        repeated = app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual(repeated['pr']['number'], 1)
        self.assertEqual(subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip(), head)
        with self.assertRaises(app.AppError):
            app.activation_status('owner/name', self.keys, self.journals, self.transport)
        self.pr.update({'state': 'closed', 'merged_at': '2025-12-13T00:00:00Z', 'merge_commit_sha': 'b' * 40})
        completed = app.activation_status('owner/name', self.keys, self.journals, self.transport)
        self.assertEqual(completed['status'], 'complete')
        self.assertEqual(completed['mergeCommit'], 'b' * 40)

    def test_activation_status_reconciles_missing_rest_merge_commit(self):
        app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.pr.update({'state': 'closed', 'merged_at': '2025-12-13T00:00:00Z', 'merge_commit_sha': None})
        completed = app.activation_status('owner/name', self.keys, self.journals, self.transport)
        self.assertEqual(completed['status'], 'complete')
        self.assertEqual(completed['mergeCommit'], 'c' * 40)

    def test_activation_preserves_and_refuses_dirty_clone(self):
        (self.clone / 'unrelated.txt').write_text('preserve')
        with self.assertRaises(app.AppError):
            app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual((self.clone / 'unrelated.txt').read_text(), 'preserve')
        self.assertIsNone(self.pr)

    def test_post_activation_installation_migration_updates_only_identity(self):
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        record['accepted']['previousActivation'] = {'installationId': 777}
        record['accepted']['installation']['id'] = 888
        path = self.clone / '.ai/council/project.json'
        model = json.loads(path.read_text())
        model['delivery']['authStatus'] = 'app-ready'
        model['delivery']['app'] = {'appId': '12345', 'installationId': 777}
        path.write_text(json.dumps(model, indent=2) + '\n')
        subprocess.run(['git', '-C', str(self.clone), 'add', '.ai/council/project.json'], check=True)
        subprocess.run(['git', '-C', str(self.clone), 'commit', '-q', '-m', 'Activate App'], check=True)
        base = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
        app.write_activation_config(self.clone, record, base, False)
        activated = json.loads(path.read_text())
        self.assertEqual(activated['delivery']['app'], {'appId': '12345', 'installationId': 888})
        self.assertEqual(activated['delivery']['authStatus'], 'app-ready')

    def test_clean_uncommitted_migration_branch_recovers(self):
        branch = app.activation_markers(self.journals, self.identity)['branch']
        subprocess.run(['git', '-C', str(self.clone), 'switch', '-q', '-c', branch], check=True)
        result = app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['pr']['number'], 1)

    def test_premerge_reinstall_requires_human_closed_unmerged_pr(self):
        with self.assertRaises(app.AppError):
            app.validate_previous_activation({'state': 'OPEN'})
        app.validate_previous_activation({'state': 'CLOSED'})
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        record['accepted']['installation']['id'] = 888
        record['accepted']['previousActivation'] = {'installationId': 777, 'prState': 'CLOSED'}
        path = self.clone / '.ai/council/project.json'
        base_body = path.read_bytes()
        app.write_activation_config(self.clone, record, self.base, False)
        self.assertEqual(json.loads(path.read_text())['delivery']['app']['installationId'], 888)
        path.write_bytes(base_body)
        record['accepted']['previousActivation']['prState'] = 'MERGED'
        with self.assertRaises(app.AppError):
            app.write_activation_config(self.clone, record, self.base, False)

    def test_closed_premerge_pr_is_replaced_through_new_installation_branch(self):
        first = app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual(first['status'], 'awaiting-human-merge')
        self.pr['state'] = 'closed'
        old_pr = self.pr
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        record['accepted']['installation']['id'] = 888
        app.write_app_journal(self.journals, record)
        subprocess.run(['git', '-C', str(self.clone), 'switch', '-q', 'main'], check=True)
        def reinstalled(method, path, payload=None, credential=None):
            if path == '/app/installations/888':
                return {
                    'id': 888, 'app_id': 12345, 'repository_selection': 'selected',
                    'account': {'login': 'owner'}, 'permissions': dict(app.APP_PERMISSIONS),
                }
            if path == '/app/installations/888/access_tokens':
                return {
                    'token': 'ghs_reinstall_test',
                    'expires_at': (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).isoformat().replace('+00:00', 'Z'),
                    'permissions': payload['permissions'],
                    'repository_selection': 'selected',
                    'repositories': [{'id': 4242, 'node_id': 'R_test', 'full_name': 'owner/name'}],
                }
            if path == '/repos/owner/name/pulls' and method == 'POST':
                head = subprocess.check_output(['git', '-C', str(self.clone), 'rev-parse', 'HEAD'], text=True).strip()
                self.pr = {
                    'number': 2, 'html_url': 'https://github.com/owner/name/pull/2',
                    'title': payload['title'], 'body': payload['body'], 'state': 'open',
                    'head': {'ref': payload['head'], 'sha': head}, 'base': {'ref': payload['base']},
                    'merged_at': None, 'merge_commit_sha': None,
                }
                return self.pr
            if path == '/repos/owner/name/pulls/1':
                return old_pr
            return self.transport(method, path, payload, credential)
        result = app.activate_app('owner/name', self.clone, self.keys, self.journals, reinstalled, now=self.now)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['pr']['number'], 2)
        record = app.load_app_journal(self.journals, app.app_journal_key(self.identity))
        self.assertEqual(record['accepted']['previousActivation']['prState'], 'CLOSED')
        self.assertEqual(record['accepted']['activation']['installationId'], 888)
        self.assertTrue(record['accepted']['activation']['branch'].endswith('-888'))

    def test_lost_push_reconciles_exact_remote_head(self):
        original_run = subprocess.run
        def runner(arguments, **kwargs):
            arguments = [str(self.bare) if value == self.remote else value for value in arguments]
            result = original_run(arguments, **kwargs)
            if 'push' in arguments:
                raise subprocess.CalledProcessError(1, arguments, stderr='lost push')
            return result
        with mock.patch('tools.council_github_app.subprocess.run', side_effect=runner):
            result = app.activate_app('owner/name', self.clone, self.keys, self.journals, self.transport, now=self.now)
        self.assertEqual(result['status'], 'awaiting-human-merge')
        self.assertEqual(result['pr']['number'], 1)


if __name__ == '__main__':
    unittest.main()
