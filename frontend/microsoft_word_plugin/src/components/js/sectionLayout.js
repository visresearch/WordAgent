import { orderedSectionEdits } from '../../../../shared/js/sectionEdits.mjs';
import api from './api.js';
import { assertRevisionDocumentTarget } from './revisionPreview.mjs';
import { encodeOfficeDocument, readOfficeDocumentFile } from './documentFiles.js';
import { templateEndpoint, templateRequest } from '../../../../shared/js/documentTemplates.mjs';

const variants = { default: 'Primary', first: 'FirstPage', even: 'EvenPages' };

async function inspectFile(file, edit) {
  const form = new FormData();
  form.append('original', file, 'document.docx');
  if (edit) form.append('edit', JSON.stringify(edit));
  return templateRequest(templateEndpoint(api.getConfig().baseURL, 'live', 'section-layout'), { method: 'POST', body: form });
}

export async function handleSectionLayout(request, isCurrent = () => true) {
  assertRevisionDocumentTarget(request.docId);
  const file = await readOfficeDocumentFile(globalThis.Office?.FileType?.Compressed ?? 'compressed');
  const layout = await (await inspectFile(file)).json();
  if (request.type === 'read_section_layout') return { layoutResult: layout };
  const edits = orderedSectionEdits(request.settings, layout.sections.length);
  const needsCopy = edits.some(edit => requiresCopy(edit, layout.sections[edit.section - 1]));
  if (needsCopy) {
    const bytes = await (await inspectFile(file, edits)).blob();
    const base64 = await encodeOfficeDocument(bytes);
    if (!isCurrent()) throw new Error('操作已停止。');
    const opened = await api.createDocument(base64);
    if (!opened.success) throw new Error(opened.error);
    return { layoutResult: { destination: 'newDocument', sections: edits.map(e => e.section),
      message: '已在新 Word 窗口打开修改后的副本，原文档保持不变。请另存副本，并在新窗口继续编辑。' } };
  }
  await globalThis.Word.run(async context => {
    const sections = context.document.sections;
    sections.load('items');
    await context.sync();
    if (!isCurrent()) throw new Error('操作已停止。');
    for (const edit of edits) await applySection(context, sections.items[edit.section - 1], edit);
    await context.sync();
  });
  return { layoutResult: { destination: 'current', sections: edits.map(e => e.section) } };
}

function requiresCopy(edit, section) {
  const stories = edit.stories ?? [];
  const hasFields = stories.some(s => /\{(PAGE|NUMPAGES|SECTIONPAGES|TITLE)\}/.test(s.text ?? ''));
  const supported = (set, version) => globalThis.Office.context.requirements.isSetSupported(set, version);
  // Word can commit a clear/prefix before insertField fails, even in one sync.
  // Stage the entire request in a copy before touching any linked story or field.
  return hasFields || edit.pageFormat != null || edit.pageStart != null ||
    ((edit.differentFirstPage != null || edit.evenAndOddHeaders != null) && !supported('WordApiDesktop', '1.3')) ||
    stories.some(s => s.linkedToPrevious != null || section[s.kind][s.variant ?? 'default'].linkedToPrevious);
}

async function applySection(context, target, edit) {
  if (!target) throw new Error('目标节已变化。');
  if (edit.differentFirstPage != null) target.pageSetup.differentFirstPageHeaderFooter = edit.differentFirstPage;
  if (edit.evenAndOddHeaders != null) target.pageSetup.oddAndEvenPagesHeaderFooter = edit.evenAndOddHeaders;
  for (const change of edit.stories || []) {
    const type = variants[change.variant ?? 'default'];
    const body = change.kind === 'header' ? target.getHeader(type) : target.getFooter(type);
    if (change.text === '') body.clear();
    else if (change.text != null) body.insertText(change.text, 'Replace');
    if (change.alignment) {
      const paragraphs = body.paragraphs;
      paragraphs.load('items');
      await context.sync();
      const alignment = { left: 'Left', center: 'Centered', right: 'Right' }[change.alignment];
      for (const paragraph of paragraphs.items) paragraph.alignment = alignment;
    }
  }
}
