import assert from 'node:assert/strict';
import test from 'node:test';
import { handleSectionLayout } from '../src/components/js/sectionLayout.js';

test('reads WPS fields in anchored text boxes and rejects a bad section before changing the document', t => {
  const codes = { Count: 1, Item: () => ({ Code: { Text: ' PAGE ' } }) };
  const range = { Fields: { Count: 0 }, Text: '\r', ParagraphFormat: { Alignment: 0 },
    ShapeRange: { Count: 1, Item: () => ({ TextFrame: { HasText: true, TextRange: {
      Fields: codes, Text: '第 3 页\r', ParagraphFormat: { Alignment: 1 }
    } } }) } };
  const story = { Exists: true, LinkToPrevious: false, Range: range, PageNumbers: { NumberStyle: 1 } };
  const section = { Headers: { Item: () => story }, Footers: { Item: () => story }, PageSetup: {} };
  const doc = { Sections: { Count: 1, Item: () => section } };
  const previous = globalThis.window;
  t.after(() => { globalThis.window = previous; });
  globalThis.window = { Application: { ActiveDocument: doc } };
  const result = handleSectionLayout({ type: 'read_section_layout', docId: 0 });
  const footer = result.layoutResult.sections[0].footer.default;
  assert.deepEqual(footer.paragraphs[1], { text: '第 3 页', fields: ['PAGE'], alignment: 'center' });
  assert.throws(() => handleSectionLayout({ type: 'set_section_layout', settings: [
    { section: 1, differentFirstPage: true }, { section: 2, pageStart: 1 }
  ] }), /指定节/);
  assert.equal(section.PageSetup.DifferentFirstPageHeaderFooter, undefined);
});
