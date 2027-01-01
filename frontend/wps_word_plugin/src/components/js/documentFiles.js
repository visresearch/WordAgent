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

function sameDocument(a, b) {
  return a === b || (a?.DocID != null && a.DocID === b?.DocID);
}

// Even an invisible Open can switch tabs when Close runs in WPS. Keep all
// operations synchronous here so a later user selection is never overwritten.
export function withTemporaryDocument(app, path, { readOnly, source }, use) {
  const active = app.ActiveDocument;
  let selection;
  try { selection = app.Selection?.Range?.Duplicate; } catch { /* No active selection. */ }
  let temporary;
  try {
    const opened = app.Documents.Open(path, false, readOnly, false, '', '', false, '', '', 0, 0, false);
    if (!opened || sameDocument(active, opened) || sameDocument(source, opened) ||
        (!readOnly && !opened.FullName) ||
        (opened.FullName && opened.FullName.replace(/\\/g, '/') !== path.replace(/\\/g, '/'))) {
      throw new Error('WPS 未能独立打开临时文档。');
    }
    temporary = opened;
    return use(temporary);
  } finally {
    try {
      temporary?.Close(0);
    } finally {
      if (active && !sameDocument(active, app.ActiveDocument)) active.Activate();
      if (selection && sameDocument(active, app.ActiveDocument)) {
        const current = app.Selection;
        if (selection.Start !== current.Start || selection.End !== current.End ||
            selection.StoryType !== current.StoryType) selection.Select();
      }
    }
  }
}

// Some WPS versions expose SaveCopyAs but return without writing a file.
// Export the entire story, including its final mark (which carries section
// settings and footers), then check the result through the editor itself.
function exportLiveDocument(app, document, path) {
  const body = document.Content;
  if (!body?.ExportFragment || !app.Documents?.Open) throw new Error('WPS 无法导出全文。');
  const text = body.Text;
  body.ExportFragment(path, 12);
  if (app.FileSystem.existsSync?.(path) === false) throw new Error('WPS 未生成临时副本。');
  withTemporaryDocument(app, path, { readOnly: false, source: document }, copy => {
    // WPS 12 can append an extra paragraph when exporting the final mark.
    const extra = copy.Content.Text === text + '\r' && copy.Paragraphs.Count === document.Paragraphs.Count + 1;
    const tracking = document.TrackRevisions ?? copy.TrackRevisions;
    if (extra) {
      if (copy.TrackRevisions) copy.TrackRevisions = false;
      copy.Paragraphs.Item(copy.Paragraphs.Count).Range.Delete();
    }
    if (typeof text !== 'string' || copy.Content.Text !== text || copy.Content.OMaths?.Count !== body.OMaths?.Count ||
        ['Paragraphs', 'Sections', 'Tables', 'InlineShapes', 'Shapes', 'Revisions', 'Comments'].some(
          key => copy[key]?.Count !== document[key]?.Count
        )) throw new Error('WPS 生成的临时副本内容不完整。');
    const restoreTracking = copy.TrackRevisions !== tracking;
    if (restoreTracking) copy.TrackRevisions = tracking;
    if (extra || restoreTracking) {
      copy.Save();
      if (!copy.Saved) throw new Error('WPS 未能保存临时副本。');
    }
  });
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
    if (app.Env?.GetTempPath && app.FileSystem) {
      const directory = app.Env.GetTempPath();
      if (!isLocalPath(directory)) throw new Error('WPS 未提供本地临时目录。');
      path = `${directory.replace(/[\\/]+$/, '')}/wence-template-${requestId}.docx`;
      if (app.FileSystem.existsSync?.(path)) {
        path = null;
        throw new Error('临时文件已存在。');
      }
      if (typeof document.SaveCopyAs === 'function') {
        try {
          await document.SaveCopyAs(path, 12, false, '', false);
          return { file: documentBytes(app.FileSystem, path, '.docx'), name };
        } catch (error) {
          if (app.FileSystem.existsSync?.(path)) throw error;
        }
      }
      if (!isCurrent()) throw new Error('模板归档已停止。');
      exportLiveDocument(app, document, path);
      return { file: documentBytes(app.FileSystem, path, '.docx'), name };
    }
  } catch (error) {
    console.warn('[templates] WPS document export failed:', error);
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
