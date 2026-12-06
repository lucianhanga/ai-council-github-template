# Local document manager walking skeleton

Upload, list, and download files with exact byte retrieval and SQLite-backed restart persistence. This is a loopback-only personal-product example, not a multi-user or production service. AI search and sharing are intentionally absent.

Run from the repository root:

```bash
python3 examples/document_manager/app.py --data-dir /tmp/my-documents --port 8000
```

Open `http://127.0.0.1:8000`. Choose a nonempty file up to 5 MiB and select **Upload**. Existing documents remain available after restarting with the same data directory.

Run its focused tests with:

```bash
python3 -m unittest tests.test_document_manager -v
```

Or use the isolated non-root Docker image with a named data volume:

```bash
docker build -t council-document-manager examples/document_manager
docker volume create council-document-data
docker run -d --name council-documents \
  -p 127.0.0.1:8000:8000 \
  -v council-document-data:/data \
  council-document-manager
```

Open the same `http://127.0.0.1:8000` URL. Use `docker restart council-documents` to verify that uploaded documents persist. Stop and remove the container with `docker rm -f council-documents`; the volume remains. Remove `council-document-data` only if you intend to delete all stored documents.
