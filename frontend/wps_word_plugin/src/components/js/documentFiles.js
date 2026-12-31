export function findWpsDocument(app, docId) {
  const id = Number(docId ?? 0);
  if (id === 0) return app?.ActiveDocument;
  const documents = app?.Documents;
  for (let index = 1; index <= (documents?.Count || 0); index++) {
    const document = documents.Item(index);
    if (Number(document.DocID) === id) return document;
  }
  return null;
}

export function readWpsBinaryFile(fileSystem, path) {
  if (typeof fileSystem?.ReadFileAsArrayBuffer === 'function') {
    return fileSystem.ReadFileAsArrayBuffer(path);
  }
  if (typeof fileSystem?.readAsBinaryString === 'function') {
    return Uint8Array.from(fileSystem.readAsBinaryString(path), character => character.charCodeAt(0));
  }
  throw new Error('当前 WPS 无法读取文件。');
}

const MAX_TEMPLATE_BYTES = 50 * 1024 * 1024;
const REQUEST_ID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const isLocalPath = path => typeof path === 'string' && /^(?:[a-z]:[\\/]|\\\\|\/)/i.test(path);

function snapshotName(document, fallback, extension) {
  let title;
  try { title = document.Name; } catch (error) { /* Cloud metadata may be unavailable. */ }
  const name = String(title || fallback || 'Document').split(/[\\/]/).pop();
  return name.replace(/\.(docx?|wps)$/i, '') + extension;
}

function documentBytes(fileSystem, path, extension) {
  const bytes = new Uint8Array(readWpsBinaryFile(fileSystem, path));
  if (!bytes.length || bytes.length > MAX_TEMPLATE_BYTES) throw new Error('模板源文件为空或大于 50 MB。');
  // Do not accept an HTML cloud redirect or a stub file as a Word document.
  const signature = extension === '.docx' ? [0x50, 0x4b, 0x03, 0x04]
    : [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1];
  if (!signature.every((value, index) => bytes[index] === value)) {
    throw new Error('无法读取有效的 Word 文档文件。');
  }
  return new Blob([bytes]);
}

// Capture the live document without SaveAs/Save, closing it, or changing its cloud identity.
export async function captureWpsDocument(app, document, requestId, fallbackName, isCurrent = () => true) {
  if (!REQUEST_ID.test(requestId)) throw new Error('无效的模板归档请求 ID。');
  if (!isCurrent()) throw new Error('模板归档已停止。');
  try {
    const nativePath = document.FullName;
    const extension = /\.docx?$/i.exec(nativePath || '')?.[0].toLowerCase();
    let autosave = false;
    try { autosave = [true, -1, 1].includes(document.IsInAutosave); } catch (error) { /* Optional property. */ }
    if (isLocalPath(nativePath) && isLocalPath(document.Path) && !autosave
        && [true, -1, 1].includes(document.Saved) && extension) {
      return { file: documentBytes(app.FileSystem, nativePath, extension), name: snapshotName(document, fallbackName, extension) };
    }
  } catch (error) {
    // A cloud document can expose a local-looking path that is not readable.
  }

  const name = snapshotName(document, fallbackName, '.docx');
  let path;
  try {
    if (typeof document.SaveCopyAs === 'function' && app.Env?.GetTempPath && app.FileSystem) {
      const directory = app.Env.GetTempPath();
      if (!isLocalPath(directory)) throw new Error('WPS 未提供本地临时目录。');
      path = `${directory.replace(/[\\/]+$/, '')}/wence-template-${requestId}.docx`;
      await document.SaveCopyAs(path, 12, false, '', false); // wdFormatXMLDocument; no recent-file entry
      return { file: documentBytes(app.FileSystem, path, '.docx'), name };
    }
  } catch (error) {
    console.warn('[templates] WPS SaveCopyAs unavailable:', error);
  } finally {
    if (path) {
      try {
        if (typeof app.FileSystem.unlinkSync === 'function') app.FileSystem.unlinkSync(path);
        else app.FileSystem.Remove(path);
      } catch (error) { /* The temporary file may never have been created. */ }
    }
  }

  if (!isCurrent()) throw new Error('模板归档已停止。');
  throw new Error('当前 WPS 无法导出此文档的完整副本。请先在 WPS 中将文档保存到本地，再归档模板。');
}
