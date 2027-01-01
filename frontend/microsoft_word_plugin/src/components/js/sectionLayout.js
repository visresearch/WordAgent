import { orderedSectionEdits } from '../../../../shared/js/sectionEdits.mjs';
import { assertRevisionDocumentTarget } from './revisionPreview.mjs';
import { exportImageToTemp } from './docxJsonConverter.js';
import { encodeOfficeDocument, readOfficeDocumentFile } from './documentFiles.js';

const variants = { default: 'Primary', first: 'FirstPage', even: 'EvenPages' };
const fields = { PAGE: 'Page', NUMPAGES: 'NumPages', SECTIONPAGES: 'SectionPages', TITLE: 'Title' };
const supported = (set, version) => globalThis.Office?.context?.requirements?.isSetSupported?.(set, version) === true;

function story(section, kind, variant) {
  const type = variants[variant ?? 'default'];
  return kind === 'header' ? section.getHeader(type) : section.getFooter(type);
}

async function getSections(context, document) {
  const sections = document.sections;
  sections.load('items');
  await context.sync();
  return sections.items;
}

// Office.js exposes the effective stories, but not their linkage or the
// section's page number restart settings. Unknown values must stay unknown.
export async function readSectionLayout({ exportImages = false } = {}) {
  return globalThis.Word.run(async context => {
    const sections = await getSections(context, context.document);
    const hasSetup = supported('WordApiDesktop', '1.3');
    const stories = [];
    const entries = sections.map((section, index) => {
      if (hasSetup) section.pageSetup.load('differentFirstPageHeaderFooter,oddAndEvenPagesHeaderFooter');
      const entry = { section: index + 1, header: {}, footer: {}, pageStart: null, pageFormat: null };
      for (const kind of ['header', 'footer']) {
        for (const variant of Object.keys(variants)) {
          const body = story(section, kind, variant);
          body.paragraphs.load('items/text,items/alignment');
          body.inlinePictures.load('items/width,items/height,items/altTextDescription,items/altTextTitle');
          const data = entry[kind][variant] = { linkedToPrevious: index ? null : false };
          stories.push({ body, data });
        }
      }
      return entry;
    });
    await context.sync();
    for (const { body } of stories) {
      for (const paragraph of body.paragraphs.items) paragraph.fields.load('items/code');
    }
    await context.sync();
    for (const { body, data } of stories) {
      data.paragraphs = body.paragraphs.items.map(p => ({
        text: p.text, alignment: p.alignment === 'Centered' ? 'center' : p.alignment?.toLowerCase(),
        fields: p.fields.items.map(field => field.code.trim())
      }));
      data.images = [];
      for (const pic of body.inlinePictures.items) {
        const image = { width: pic.width, height: pic.height, altText: pic.altTextDescription || pic.altTextTitle || '' };
        if (pic.altTextTitle) image.altTextTitle = pic.altTextTitle;
        if (exportImages) {
          const exported = await exportImageToTemp(pic, context);
          if (exported.saved) image.url = exported.url;
        }
        data.images.push(image);
      }
    }
    entries.forEach((entry, index) => {
      entry.differentFirstPage = hasSetup ? sections[index].pageSetup.differentFirstPageHeaderFooter : null;
    });
    return { version: 1, sections: entries,
      evenAndOddHeaders: hasSetup ? sections[0]?.pageSetup.oddAndEvenPagesHeaderFooter : null };
  });
}

function checkCapabilities(edits) {
  let needsCopy = false;
  for (const edit of edits) {
    if (edit.pageFormat != null || edit.pageStart != null) {
      throw new Error('当前 Word 加载项接口无法设置页码格式或起始页码，请在编辑器中设置。');
    }
    if ((edit.differentFirstPage != null || edit.evenAndOddHeaders != null) && !supported('WordApiDesktop', '1.3')) {
      throw new Error('当前 Word 不支持通过接口设置首页或奇偶页。');
    }
    for (const change of edit.stories ?? []) {
      if (edit.section > 1 || change.linkedToPrevious === true) {
        throw new Error('Word 加载项无法确认或更改“链接到前一节”，为避免改动其他节，未写入页眉页脚。');
      }
      if (/\{(PAGE|NUMPAGES|SECTIONPAGES|TITLE)\}/.test(change.text ?? '')) needsCopy = true;
    }
  }
  if (needsCopy && (!supported('WordApiHiddenDocument', '1.3') || !supported('WordApi', '1.5') ||
      globalThis.Office.context.platform === 'OfficeOnline')) {
    throw new Error('当前 Word 不支持在独立副本中插入动态域，未修改原文档。');
  }
  return needsCopy;
}

export async function handleSectionLayout(request, isCurrent = () => true) {
  assertRevisionDocumentTarget(request.docId);
  if (!isCurrent()) throw new Error('操作已停止。');
  if (request.type === 'read_section_layout') return { layoutResult: await readSectionLayout() };
  return globalThis.Word.run(async context => {
    const sections = await getSections(context, context.document);
    const edits = orderedSectionEdits(request.settings, sections.length);
    const copy = checkCapabilities(edits);
    let targetSections = sections;
    let created;
    if (copy) {
      // Only Word opens the unmodified export. It must finish inserting all
      // fields in the hidden document before the user sees the new window.
      const file = await readOfficeDocumentFile(globalThis.Office.FileType?.Compressed ?? 'compressed');
      if (!isCurrent()) throw new Error('操作已停止。');
      created = context.application.createDocument(await encodeOfficeDocument(file));
      targetSections = await getSections(context, created);
    }
    for (const edit of edits) {
      if (!isCurrent()) throw new Error('操作已停止。');
      await applySection(context, targetSections[edit.section - 1], edit);
    }
    await context.sync();
    const layoutResult = { destination: 'current', sections: edits.map(e => e.section) };
    if (created) {
      if (!isCurrent()) throw new Error('操作已停止。');
      created.open();
      await context.sync();
      layoutResult.destination = 'newDocument';
      layoutResult.message = '已在新 Word 窗口打开修改后的副本，原文档保持不变。请另存副本，并在新窗口继续编辑。';
    }
    return { layoutResult };
  });
}

async function applySection(context, target, edit) {
  if (!target) throw new Error('目标节已变化。');
  if (edit.differentFirstPage != null) target.pageSetup.differentFirstPageHeaderFooter = edit.differentFirstPage;
  if (edit.evenAndOddHeaders != null) target.pageSetup.oddAndEvenPagesHeaderFooter = edit.evenAndOddHeaders;
  for (const change of edit.stories || []) {
    const body = story(target, change.kind, change.variant);
    if (change.text === '') body.clear();
    else if (change.text != null) {
      const parts = change.text.split(/(\{(?:PAGE|NUMPAGES|SECTIONPAGES|TITLE)\})/);
      if (parts.length === 1) body.insertText(change.text, 'Replace');
      else {
        body.clear();
        parts.forEach((part, i) => {
          if (i % 2) body.getRange('End').insertField('End', fields[part.slice(1, -1)]);
          else if (part) body.insertText(part, 'End');
        });
      }
    }
    if (change.alignment) {
      const paragraphs = body.paragraphs;
      paragraphs.load('items');
      await context.sync();
      const alignment = { left: 'Left', center: 'Centered', right: 'Right' }[change.alignment];
      for (const paragraph of paragraphs.items) paragraph.alignment = alignment;
    }
  }
}
