const form = document.getElementById('document-form');
const input = document.getElementById('document-input');
const upload = document.getElementById('upload-button');
const status = document.getElementById('document-status');
const list = document.getElementById('document-list');
let inputVersion = 0;

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, options = {}) {
  const response = await fetch(path, {cache: 'no-store', ...options});
  let payload = {};
  try { payload = await response.json(); } catch { payload = {}; }
  if (!response.ok) {
    const error = new Error(payload.error || `Request failed (${response.status})`);
    error.kind = 'http';
    throw error;
  }
  return payload;
}

async function loadDocuments() {
  const model = await request('/api/documents');
  const documents = Array.isArray(model.documents) ? model.documents : [];
  const cards = documents.map((document) => {
    const card = element('li', '', 'document-card');
    card.dataset.documentId = document.id;
    card.append(element('h3', document.name));
    const created = new Date(document.createdAt).toLocaleString();
    card.append(element('p', `${document.size} bytes · ${document.mediaType} · ${created}`, 'document-metadata'));
    const link = element('a', `Download ${document.name}`);
    link.href = `/api/documents/${encodeURIComponent(document.id)}/content`;
    link.download = document.name;
    card.append(link);
    return card;
  });
  list.replaceChildren(...cards);
  if (!status.textContent.startsWith('Uploaded')) status.textContent = `${documents.length} documents available.`;
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = input.files[0];
  if (!file) return;
  const submittedVersion = inputVersion;
  upload.disabled = true;
  input.removeAttribute('aria-invalid');
  status.textContent = `Uploading ${file.name}…`;
  let document;
  try {
    document = await request(`/api/documents?name=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      headers: {
        'Content-Type': file.type || 'application/octet-stream',
        'X-Document-Upload': '1',
      },
      body: file,
    });
  } catch (error) {
    if (error.kind === 'http') {
      input.setAttribute('aria-invalid', 'true');
      status.textContent = `Upload failed: ${error.message}`;
    } else {
      status.textContent = `Upload outcome uncertain: ${error.message}. Refresh the document list and reconcile before retrying.`;
    }
    return;
  } finally {
    upload.disabled = false;
  }
  if (inputVersion === submittedVersion) {
    form.reset();
    status.textContent = `Uploaded ${document.name}.`;
  } else {
    status.textContent = `Uploaded ${document.name}. The newer file selection is not uploaded.`;
  }
  try {
    await loadDocuments();
  } catch (error) {
    status.textContent = `Uploaded ${document.name}.${inputVersion === submittedVersion ? '' : ' The newer file selection is not uploaded.'} list refresh failed: ${error.message}`;
  }
});

input.addEventListener('input', () => {
  inputVersion += 1;
  input.removeAttribute('aria-invalid');
});
loadDocuments().catch((error) => { status.textContent = `Documents unavailable: ${error.message}`; });
