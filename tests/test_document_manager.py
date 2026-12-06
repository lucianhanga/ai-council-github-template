import http.client
import importlib
import importlib.util
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]


class DocumentManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('examples.document_manager.app'), 'document manager application is missing')
        self.app = importlib.import_module('examples.document_manager.app')
        self.store = self.app.DocumentStore(self.root / 'store')
        self.server = self.app.create_server('127.0.0.1', 0, self.root / 'http-data')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        request = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), dict(response.headers)
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.read(), dict(error.headers)
            finally:
                error.close()

    def upload(self, name, content, media_type='text/plain'):
        return self.request('POST', '/api/documents?' + urllib.parse.urlencode({'name': name}), content, {
            'Content-Type': media_type, 'Origin': self.base, 'X-Document-Upload': '1',
        })

    def test_store_and_http_upload_list_download_preserve_exact_content(self):
        status, first_body, _ = self.upload('notes.txt', b'first\x00bytes')
        self.assertEqual(status, 201, first_body)
        first = json.loads(first_body)
        status, second_body, _ = self.upload('résumé <private>.txt', 'second document'.encode(), 'text/plain;charset=utf-8')
        self.assertEqual(status, 201, second_body)
        second = json.loads(second_body)
        self.assertEqual(str(uuid.UUID(first['id'])), first['id'])
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(first['size'], len(b'first\x00bytes'))
        self.assertEqual(second['name'], 'résumé <private>.txt')
        self.assertNotIn('storagePath', json.dumps(second))
        status, listing_body, _ = self.request('GET', '/api/documents')
        listing = json.loads(listing_body)
        self.assertEqual(status, 200)
        self.assertEqual([item['id'] for item in listing['documents']], [second['id'], first['id']])
        status, content, headers = self.request('GET', f"/api/documents/{first['id']}/content")
        self.assertEqual(status, 200)
        self.assertEqual(content, b'first\x00bytes')
        self.assertEqual(headers['Content-Type'], 'text/plain')
        self.assertIn('attachment', headers['Content-Disposition'])
        status, content, headers = self.request('GET', f"/api/documents/{second['id']}/content")
        self.assertEqual(content, 'second document'.encode())
        self.assertIn("filename*=UTF-8''r%C3%A9sum%C3%A9%20%3Cprivate%3E.txt", headers['Content-Disposition'])
        self.assertNotIn('\r', headers['Content-Disposition'])
        self.assertNotIn('\n', headers['Content-Disposition'])

    def test_restart_retains_listing_and_exact_bytes(self):
        first = json.loads(self.upload('persistent.md', b'persist me', 'text/markdown')[1])
        self.stop_server()
        self.server = self.app.create_server('127.0.0.1', 0, self.root / 'http-data')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        listing = json.loads(self.request('GET', '/api/documents')[1])
        self.assertEqual([item['id'] for item in listing['documents']], [first['id']])
        self.assertEqual(self.request('GET', f"/api/documents/{first['id']}/content")[1], b'persist me')

    def test_invalid_uploads_and_routes_are_bounded_without_retained_documents(self):
        cases = (
            ('/api/documents', b'content'),
            ('/api/documents?name=', b'content'),
            ('/api/documents?name=' + 'x' * 256, b'content'),
            ('/api/documents?name=empty.txt', b''),
            ('/api/documents?name=duplicate.txt&name=other.txt', b'content'),
            ('/api/documents?name=unknown.txt&extra=value', b'content'),
        )
        for path, body in cases:
            with self.subTest(path=path):
                status, response, _ = self.request('POST', path, body, {
                    'Origin': self.base, 'X-Document-Upload': '1', 'Content-Type': 'text/plain',
                })
                self.assertIn(status, (400, 422))
                self.assertTrue(json.loads(response)['error'])
                self.assertLess(len(response), 1000)
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        connection.putrequest('POST', '/api/documents?name=oversized.txt')
        connection.putheader('Content-Length', str(self.app.MAX_DOCUMENT_BYTES + 1))
        connection.putheader('Origin', self.base)
        connection.putheader('X-Document-Upload', '1')
        connection.endheaders()
        response = connection.getresponse()
        self.assertEqual(response.status, 413)
        response.read()
        connection.close()
        listing = json.loads(self.request('GET', '/api/documents')[1])
        self.assertEqual(listing['documents'], [])
        self.assertEqual(list(self.root.glob('http-data/files/*')), [])

    def test_unknown_malformed_and_unsupported_requests_never_expose_internals(self):
        for path in (
            '/api/documents/not-a-uuid/content',
            f'/api/documents/{uuid.uuid4()}/content',
            '/api/documents/../content',
            '/api/unknown',
        ):
            status, response, _ = self.request('GET', path)
            self.assertIn(status, (404, 422))
            self.assertLess(len(response), 1000)
            self.assertNotIn(str(self.root), response.decode())
            self.assertNotIn('Traceback', response.decode())
        self.assertEqual(self.request('DELETE', '/api/documents')[0], 405)

    def test_failed_metadata_write_does_not_list_or_retain_content(self):
        with mock.patch.object(self.store, '_insert', side_effect=OSError('injected database failure')):
            with self.assertRaises(OSError):
                self.store.create('failure.txt', 'text/plain', b'must not be listed')
        self.assertEqual(self.store.list(), [])
        self.assertEqual(list((self.root / 'store' / 'files').iterdir()), [])

    @unittest.skipUnless(os.environ.get('RUN_DOCUMENT_MANAGER_DOCKER') == '1', 'explicit Docker acceptance')
    def test_docker_upload_download_non_root_and_restart_persistence(self):
        suffix = uuid.uuid4().hex
        image = f'document-manager-test:{suffix}'
        container = f'document-manager-test-{suffix}'
        volume = f'document-manager-test-{suffix}'
        def run(*args):
            return subprocess.run(args, capture_output=True, text=True, timeout=180, check=True).stdout.strip()
        try:
            run('docker', 'build', '-t', image, str(ROOT / 'examples/document_manager'))
            run('docker', 'run', '-d', '--name', container, '-p', '127.0.0.1::8000', '-v', f'{volume}:/data', image)
            user = run('docker', 'inspect', '-f', '{{.Config.User}}', container)
            self.assertNotIn(user, ('', '0', 'root'))
            address = run('docker', 'port', container, '8000/tcp').splitlines()[0]
            self.base = f'http://{address}'
            def wait_ready():
                for attempt in range(50):
                    try:
                        if self.request('GET', '/api/documents')[0] == 200:
                            return
                    except OSError:
                        pass
                    import time
                    time.sleep(0.1)
                self.fail('Docker document manager did not become ready')
            wait_ready()
            created = json.loads(self.upload('docker.txt', b'docker persistent bytes')[1])
            self.assertEqual(self.request('GET', f"/api/documents/{created['id']}/content")[1], b'docker persistent bytes')
            run('docker', 'restart', container)
            address = run('docker', 'port', container, '8000/tcp').splitlines()[0]
            self.base = f'http://{address}'
            try:
                wait_ready()
            except AssertionError:
                state = run('docker', 'inspect', '-f', '{{json .State}}', container)
                ports = run('docker', 'port', container)
                logs = run('docker', 'logs', container)
                self.fail(f'Container restart failed: state={state}; ports={ports}; base={self.base}; logs={logs}')
            self.assertEqual(self.request('GET', f"/api/documents/{created['id']}/content")[1], b'docker persistent bytes')
        finally:
            subprocess.run(['docker', 'rm', '-f', container], capture_output=True)
            subprocess.run(['docker', 'volume', 'rm', volume], capture_output=True)
            subprocess.run(['docker', 'rmi', image], capture_output=True)

    def test_foreign_host_and_origin_are_refused_before_read_or_write(self):
        status, _, _ = self.request('GET', '/api/documents', headers={'Host': 'attacker.example'})
        self.assertEqual(status, 403)
        status, _, _ = self.request('POST', '/api/documents?name=foreign.txt', b'foreign', {
            'Host': f'127.0.0.1:{self.server.server_port}', 'Origin': 'https://attacker.example',
            'X-Document-Upload': '1', 'Content-Type': 'text/plain',
        })
        self.assertEqual(status, 403)
        status, _, _ = self.request('POST', '/api/documents?name=missing-marker.txt', b'foreign', {
            'Origin': self.base, 'Content-Type': 'text/plain',
        })
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(self.request('GET', '/api/documents')[1])['documents'], [])

    def test_conflicting_content_lengths_are_rejected_and_connection_closes(self):
        with socket.create_connection(('127.0.0.1', self.server.server_port), timeout=5) as connection:
            request = (
                'POST /api/documents?name=ambiguous.txt HTTP/1.1\r\n'
                f'Host: 127.0.0.1:{self.server.server_port}\r\n'
                f'Origin: {self.base}\r\n'
                'X-Document-Upload: 1\r\nContent-Type: text/plain\r\n'
                'Content-Length: 1\r\nContent-Length: 2\r\n\r\nx'
            ).encode()
            connection.sendall(request)
            response = connection.recv(4096)
        self.assertIn(b' 400 ', response)
        self.assertIn(b'Connection: close', response)
        self.assertEqual(json.loads(self.request('GET', '/api/documents')[1])['documents'], [])

    def test_non_ascii_media_type_is_rejected_before_storage(self):
        with self.assertRaises(self.app.DocumentError):
            self.store.create('invalid-media.txt', 'text/€', b'content')
        self.assertEqual(self.store.list(), [])

    def test_cli_help_exposes_local_startup_options(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'examples/document_manager/app.py'), '--help'],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--data-dir', result.stdout)
        self.assertIn('--host', result.stdout)
        self.assertIn('--port', result.stdout)


if __name__ == '__main__':
    unittest.main()
