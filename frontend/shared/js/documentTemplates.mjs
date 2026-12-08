export function templateEndpoint(baseURL, id = '', action = '') {
  const root = `${baseURL}/api/templates`;
  return id ? `${root}/${encodeURIComponent(id)}${action ? `/${action}` : ''}` : root;
}

export async function templateRequest(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(typeof problem?.detail === 'string' ? problem.detail : `HTTP ${response.status}`);
  }
  return response;
}

export async function downloadTemplateFile(url, name) {
  const response = await templateRequest(url);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = name;
  link.target = '_blank';
  link.rel = 'noopener';
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    // Let the host start reading the blob before releasing it.
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
}

export async function archiveDocumentTemplate(baseURL, request, snapshot) {
  const form = new FormData();
  form.append('template_id', request.requestId);
  form.append('name', request.name);
  form.append('instructions', request.instructions);
  if (snapshot.preview?.size && snapshot.preview.size <= 50 * 1024 * 1024) form.append('preview', snapshot.preview, 'preview.pdf');
  form.append('original', snapshot.file, snapshot.name);
  if (snapshot.format) form.append('original_format', snapshot.format);
  form.append('document_json', new Blob([JSON.stringify(snapshot.document)], { type: 'application/json' }), 'document.json');
  const response = await templateRequest(templateEndpoint(baseURL), { method: 'POST', body: form });
  return response.json();
}
