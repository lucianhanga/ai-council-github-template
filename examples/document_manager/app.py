#!/usr/bin/env python3
import argparse
import datetime
import json
import os
import pathlib
import re
import sqlite3
import tempfile
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_DOCUMENTS = 1000
UUID_PATH = re.compile(r'^/api/documents/([0-9a-f-]{36})/content$')
MEDIA_TYPE = re.compile(r"[A-Za-z0-9!#$&^_.+*-]+/[A-Za-z0-9!#$&^_.+*-]+(?:\s*;\s*[A-Za-z0-9!#$&^_.+*-]+=[A-Za-z0-9!#$&^_.+*-]+)?")


class DocumentError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class DocumentStore:
    def __init__(self, root):
        self.root = pathlib.Path(root).absolute()
        if self.root.is_symlink():
            raise DocumentError(503, 'Document storage is unavailable')
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.root.chmod(0o700)
        self.files = self.root / 'files'
        if self.files.is_symlink():
            raise DocumentError(503, 'Document storage is unavailable')
        self.files.mkdir(mode=0o700, exist_ok=True)
        self.files.chmod(0o700)
        self.database = self.root / 'documents.sqlite3'
        if self.database.is_symlink():
            raise DocumentError(503, 'Document storage is unavailable')
        self.lock = threading.Lock()
        self.connection = sqlite3.connect(self.database, check_same_thread=False)
        self.connection.execute('PRAGMA journal_mode=WAL')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                media_type TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        self.connection.commit()
        self.database.chmod(0o600)

    @staticmethod
    def validate_name(name):
        if not isinstance(name, str) or not name.strip() or len(name) > 255 or '\x00' in name:
            raise DocumentError(422, 'A nonempty filename of at most 255 characters is required')
        return name

    @staticmethod
    def validate_media_type(value):
        if not isinstance(value, str) or len(value) > 200 or not MEDIA_TYPE.fullmatch(value):
            raise DocumentError(422, 'A valid ASCII media type is required')
        return value

    def create(self, name, media_type, content):
        name = self.validate_name(name)
        media_type = self.validate_media_type(media_type)
        if not isinstance(content, bytes) or not 1 <= len(content) <= MAX_DOCUMENT_BYTES:
            raise DocumentError(422, 'Document content must be nonempty and at most 5 MiB')
        identifier = str(uuid.uuid4())
        metadata = {
            'id': identifier, 'name': name, 'mediaType': media_type,
            'size': len(content),
            'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
        }
        target = self.files / identifier
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.files, prefix='.upload-', delete=False) as output:
                temporary = pathlib.Path(output.name)
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            temporary.chmod(0o600)
            os.replace(temporary, target)
            temporary = None
            self._insert(metadata)
        except Exception:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise
        return metadata

    def _insert(self, metadata):
        with self.lock, self.connection:
            self.connection.execute(
                'INSERT INTO documents (id, name, media_type, size, created_at) VALUES (?, ?, ?, ?, ?)',
                (metadata['id'], metadata['name'], metadata['mediaType'], metadata['size'], metadata['createdAt']),
            )

    @staticmethod
    def _metadata(row):
        return {
            'id': row[0], 'name': row[1], 'mediaType': row[2], 'size': row[3], 'createdAt': row[4],
        }

    def list(self):
        with self.lock:
            rows = self.connection.execute(
                'SELECT id, name, media_type, size, created_at FROM documents ORDER BY created_at DESC, rowid DESC LIMIT ?',
                (MAX_DOCUMENTS,),
            ).fetchall()
        return [self._metadata(row) for row in rows]

    def get(self, identifier):
        try:
            parsed = uuid.UUID(identifier)
        except (ValueError, AttributeError):
            raise DocumentError(422, 'Document ID is invalid')
        if str(parsed) != identifier:
            raise DocumentError(422, 'Document ID is invalid')
        with self.lock:
            row = self.connection.execute(
                'SELECT id, name, media_type, size, created_at FROM documents WHERE id = ?', (identifier,),
            ).fetchone()
        if row is None:
            raise DocumentError(404, 'Document not found')
        return self._metadata(row)

    def read(self, identifier):
        metadata = self.get(identifier)
        path = self.files / identifier
        if path.is_symlink() or not path.is_file():
            raise DocumentError(503, 'Document content is unavailable')
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        try:
            with os.fdopen(descriptor, 'rb') as source:
                content = source.read(MAX_DOCUMENT_BYTES + 1)
        except Exception:
            raise DocumentError(503, 'Document content is unavailable')
        if len(content) != metadata['size'] or len(content) > MAX_DOCUMENT_BYTES:
            raise DocumentError(503, 'Document content is unavailable')
        return metadata, content

    def close(self):
        self.connection.close()


class DocumentHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, data_dir):
        self.store = DocumentStore(data_dir)
        super().__init__(address, DocumentHandler)

    def server_close(self):
        super().server_close()
        self.store.close()


class DocumentHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _valid_host(self):
        hosts = self.headers.get_all('Host') or []
        if len(hosts) != 1 or not re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?', hosts[0]):
            self._json(403, {'error': 'Invalid host'})
            return False
        if ':' in hosts[0] and not 1 <= int(hosts[0].rsplit(':', 1)[1]) <= 65535:
            self._json(403, {'error': 'Invalid host'})
            return False
        return True

    def _valid_upload_origin(self):
        if self.headers.get('X-Document-Upload') != '1':
            self._json(403, {'error': 'Invalid upload authority'})
            return False
        origins = self.headers.get_all('Origin') or []
        if origins and origins != [f"http://{self.headers.get('Host')}"]:
            self._json(403, {'error': 'Invalid upload origin'})
            return False
        return True

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        if self.close_connection:
            self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)

    def _error(self, error):
        if self.command == 'POST':
            self.close_connection = True
        self._json(error.status, {'error': str(error)[:300]})

    def _static(self, path):
        files = {'/': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css'}
        if path not in files:
            self._json(404, {'error': 'Not found'})
            return
        target = pathlib.Path(__file__).resolve().parent / 'static' / files[path]
        try:
            body = target.read_bytes()
        except OSError:
            self._json(503, {'error': 'Application assets are unavailable'})
            return
        content_types = {'index.html': 'text/html; charset=utf-8', 'app.js': 'text/javascript; charset=utf-8', 'style.css': 'text/css; charset=utf-8'}
        self.send_response(200)
        self.send_header('Content-Type', content_types[files[path]])
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._valid_host():
            return
        try:
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path in ('/', '/app.js', '/style.css') and not parsed.query:
                self._static(parsed.path)
                return
            if parsed.path == '/api/documents' and not parsed.query:
                self._json(200, {'documents': self.server.store.list()})
                return
            match = UUID_PATH.fullmatch(parsed.path)
            if match and not parsed.query:
                metadata, content = self.server.store.read(match.group(1))
                fallback = ''.join(character if character.isascii() and (character.isalnum() or character in '._-') else '_' for character in metadata['name']).strip('.') or 'document'
                disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{urllib.parse.quote(metadata['name'], safe='')}"
                self.send_response(200)
                self.send_header('Content-Type', metadata['mediaType'])
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Content-Disposition', disposition)
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(content)
                return
            if parsed.path.startswith('/api/documents/'):
                raise DocumentError(422, 'Document ID or route is invalid')
            self._json(404, {'error': 'Not found'})
        except DocumentError as error:
            self._error(error)
        except (OSError, sqlite3.Error):
            self._json(503, {'error': 'Document storage is unavailable'})

    def do_POST(self):
        if not self._valid_host():
            return
        try:
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path != '/api/documents':
                self._json(404, {'error': 'Not found'})
                return
            if not self._valid_upload_origin():
                self.close_connection = True
                return
            if self.headers.get_all('Transfer-Encoding'):
                raise DocumentError(400, 'Transfer encoding is not supported')
            try:
                parameters = urllib.parse.parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
            except ValueError:
                raise DocumentError(400, 'Upload query is invalid')
            if set(parameters) != {'name'} or len(parameters['name']) != 1:
                raise DocumentError(400, 'Upload requires exactly one filename')
            name = self.server.store.validate_name(parameters['name'][0])
            lengths = self.headers.get_all('Content-Length') or []
            if len(lengths) != 1 or not re.fullmatch(r'[0-9]+', lengths[0]):
                raise DocumentError(400, 'Exactly one ASCII Content-Length is required')
            length = int(lengths[0])
            if length < 1:
                raise DocumentError(422, 'Document content must be nonempty')
            if length > MAX_DOCUMENT_BYTES:
                raise DocumentError(413, 'Document exceeds 5 MiB')
            content = self.rfile.read(length)
            if len(content) != length:
                raise DocumentError(400, 'Document body is incomplete')
            metadata = self.server.store.create(name, self.headers.get('Content-Type', 'application/octet-stream'), content)
            self._json(201, metadata)
        except DocumentError as error:
            self._error(error)
        except (OSError, sqlite3.Error):
            self._json(503, {'error': 'Document storage is unavailable'})

    def do_DELETE(self):
        if self._valid_host():
            self._json(405, {'error': 'Method not allowed'})

    def do_PUT(self):
        if self._valid_host():
            self._json(405, {'error': 'Method not allowed'})

    def do_PATCH(self):
        if self._valid_host():
            self._json(405, {'error': 'Method not allowed'})


def create_server(host, port, data_dir):
    return DocumentHTTPServer((host, port), data_dir)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', default=os.environ.get('DOCUMENT_MANAGER_DATA', './document-data'))
    parser.add_argument('--host', default=os.environ.get('DOCUMENT_MANAGER_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('DOCUMENT_MANAGER_PORT', '8000')))
    args = parser.parse_args()
    server = create_server(args.host, args.port, args.data_dir)
    try:
        print(f'Document manager: http://{args.host}:{server.server_port}', flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
