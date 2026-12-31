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

test('template captures export header images once and reuse linked stories', t => {
  const logo = { Width: 30, Height: 20 };
  const header = { Exists: true, LinkToPrevious: true, Range: {
    Fields: { Count: 0 }, Text: '页眉\r', ParagraphFormat: { Alignment: 0 },
    InlineShapes: { Count: 1, Item: () => logo }
  } };
  const section = {
    Headers: { Item: i => i === 1 ? header : { Exists: false } },
    Footers: { Item: () => ({ Exists: false, PageNumbers: {} }) }, PageSetup: {}
  };
  const previous = globalThis.window;
  t.after(() => { globalThis.window = previous; });
  globalThis.window = { Application: { ActiveDocument: { Sections: { Count: 2, Item: () => section } } } };
  const exportImage = t.mock.fn(() => ({ saved: true, url: 'temp/logo.png' }));
  const request = { type: 'read_section_layout', docId: 0 };
  const [first, second] = handleSectionLayout(request, () => true, exportImage).layoutResult.sections;
  assert.deepEqual(first.header.default.images, [{ url: 'temp/logo.png', width: 30, height: 20 }]);
  assert.equal(second.header.default.linkedToPrevious, true);
  assert.equal(exportImage.mock.callCount(), 1);
  assert.equal(exportImage.mock.calls[0].arguments[0], logo);
});
