import { orderedSectionEdits } from '../../../../shared/js/sectionEdits.mjs';
import { findWpsDocument } from './documentFiles.js';

const variants = { default: 1, first: 2, even: 3 };
const formats = ['decimal', 'upperRoman', 'lowerRoman', 'upperLetter', 'lowerLetter'];
const alignments = ['left', 'center', 'right'];
const fields = { PAGE: 33, NUMPAGES: 26, SECTIONPAGES: 66, TITLE: 15 };

function storyFor(section, kind, variant) {
  return section[kind === 'header' ? 'Headers' : 'Footers'].Item(variants[variant]);
}

function textFrames(range) {
  const frames = [];
  const shapes = range.ShapeRange;
  for (let i = 1; i <= (shapes?.Count || 0); i++) {
    const frame = shapes.Item(i).TextFrame;
    if (frame?.HasText) frames.push(frame.TextRange);
  }
  return frames;
}

function describeRange(range) {
  const fields = [];
  for (let i = 1; i <= range.Fields.Count; i++) fields.push(range.Fields.Item(i).Code.Text.trim());
  return { text: range.Text.replace(/\r$/, ''), fields, alignment: alignments[range.ParagraphFormat.Alignment] ?? null };
}

function readStory(story, linkedToPrevious, exportImage) {
  if (!story.Exists) return { linkedToPrevious, paragraphs: [] };
  const range = story.Range;
  const result = { linkedToPrevious, paragraphs: [range, ...textFrames(range)].map(describeRange) };
  if (exportImage) {
    result.images = [];
    for (const key of ['InlineShapes', 'ShapeRange']) {
      try {
        const shapes = range[key];
        for (let i = 1; i <= (shapes?.Count || 0); i++) {
          const shape = shapes.Item(i);
          const image = exportImage(shape);
          if (image.saved) result.images.push({ url: image.url, width: shape.Width, height: shape.Height });
        }
      } catch (error) { /* Some hosts omit shapes for an empty story. */ }
    }
  }
  return result;
}

function readSection(section, index, exportImage) {
  const numbers = section.Footers.Item(1).PageNumbers;
  const result = { section: index, differentFirstPage: Boolean(section.PageSetup.DifferentFirstPageHeaderFooter),
    pageFormat: formats[numbers.NumberStyle] ?? numbers.NumberStyle,
    pageStart: numbers.RestartNumberingAtSection ? numbers.StartingNumber : 'continue' };
  for (const kind of ['header', 'footer']) {
    result[kind] = {};
    for (const variant of Object.keys(variants)) {
      const story = storyFor(section, kind, variant);
      const linked = index > 1 && Boolean(story.LinkToPrevious);
      result[kind][variant] = readStory(story, linked, linked ? null : exportImage);
    }
  }
  return result;
}

function replaceStory(story, text) {
  const range = story.Range;
  range.End = Math.max(range.Start, range.End - 1);
  range.Text = text;
  // Resolve positions from right to left so inserted field codes cannot shift pending matches.
  const matches = [...text.matchAll(/\{(PAGE|NUMPAGES|SECTIONPAGES|TITLE)\}/g)].reverse();
  for (const match of matches) {
    const target = story.Range;
    const start = target.Start + match.index;
    target.SetRange(start, start + match[0].length);
    const field = story.Range.Fields.Add(target, fields[match[1]]);
    field.Update();
  }
}

export function handleSectionLayout(request, isCurrent = () => true, exportImage = null) {
  const doc = findWpsDocument(window.Application, request.docId);
  if (!doc || !isCurrent()) throw new Error('目标文档已关闭或操作已停止。');
  const sections = doc.Sections;
  if (request.type === 'read_section_layout') {
    return { layoutResult: { version: 1, evenAndOddHeaders: Boolean(sections.Item(1).PageSetup.OddAndEvenPagesHeaderFooter),
      sections: Array.from({ length: sections.Count }, (_, i) => readSection(sections.Item(i + 1), i + 1, exportImage)) } };
  }
  const edits = orderedSectionEdits(request.settings, sections.Count);
  for (const edit of edits) applySection(doc, sections.Item(edit.section), edit);
  return { layoutResult: { destination: 'current', sections: edits.map(e => readSection(sections.Item(e.section), e.section)) } };
}

function applySection(doc, section, edit) {
  if (edit.evenAndOddHeaders != null) doc.PageSetup.OddAndEvenPagesHeaderFooter = edit.evenAndOddHeaders;
  if (edit.differentFirstPage != null) section.PageSetup.DifferentFirstPageHeaderFooter = edit.differentFirstPage;
  if (edit.pageFormat || edit.pageStart != null) {
    const numbers = section.Footers.Item(1).PageNumbers;
    if (edit.pageFormat) numbers.NumberStyle = formats.indexOf(edit.pageFormat);
    if (edit.pageStart != null) {
      numbers.RestartNumberingAtSection = edit.pageStart !== 'continue';
      if (edit.pageStart !== 'continue') numbers.StartingNumber = edit.pageStart;
    }
  }
  for (const storyEdit of edit.stories || []) {
    const story = storyFor(section, storyEdit.kind, storyEdit.variant ?? 'default');
    if (storyEdit.linkedToPrevious === true) {
      story.LinkToPrevious = true;
      continue;
    }
    if (storyEdit.text == null && !storyEdit.alignment && storyEdit.linkedToPrevious == null) continue;
    if (edit.section > 1 && story.LinkToPrevious) story.LinkToPrevious = false;
    if (storyEdit.text != null) replaceStory(story, storyEdit.text);
    if (storyEdit.alignment) {
      const range = story.Range;
      for (const target of [range, ...textFrames(range)]) {
        target.ParagraphFormat.Alignment = alignments.indexOf(storyEdit.alignment);
      }
    }
  }
}
