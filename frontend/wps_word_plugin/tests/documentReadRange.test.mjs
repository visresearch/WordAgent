import assert from 'node:assert/strict';
import test from 'node:test';
import { listDocuments, parseDocumentRange } from '../src/components/js/api.js';

for (const [start, end, expectedIndices] of [
  [0, -1, [0, 1, 2]],
  [0, 0, [0]],
  [1, -1, [1, 2]],
  [1, 1, [1]],
]) {
  test(`lightweight read [${start}, ${end}] preserves the requested coverage`, async t => {
    t.mock.method(console, 'log', () => {});
    const previous = globalThis.window;
    const paragraphs = ['第一段\r', '\r', '最后一段\r'].map((text, index) => ({
      ParaID: 101 + index,
      Range: { Text: text },
    }));
    globalThis.window = {
      Application: {
        ActiveDocument: {
          PageSetup: { TopMargin: 72, BottomMargin: 72, LeftMargin: 85.05, RightMargin: 56.7 },
          Paragraphs: {
            Count: paragraphs.length,
            Item(index) { return paragraphs[index - 1]; },
          },
        },
      },
    };
    t.after(() => { globalThis.window = previous; });

    const result = await parseDocumentRange(start, end, 0, null, null, 'lightweight');

    assert.equal(result.error, undefined);
    assert.equal(Object.hasOwn(result, 'meta'), false);
    assert.equal(Object.hasOwn(result, 'fields'), false);
    assert.deepEqual(result.paragraphs.map(p => p.paraIndex), expectedIndices);
    assert.deepEqual(result.paragraphs.map(p => p.paraID), expectedIndices.map(i => 101 + i));
    if (expectedIndices.includes(1)) assert.deepEqual(result.paragraphs.find(p => p.paraIndex === 1).runs, []);
  });
}

test('read pins the actual WPS document and rejects a closed named source', async t => {
  const previous = globalThis.window;
  const doc = {
    DocID: -31,
    Paragraphs: { Count: 1, Item() { return { ParaID: 5, Range: { Text: '原文' } }; } },
  };
  globalThis.window = { Application: { ActiveDocument: doc, Documents: { Count: 1, Item: () => doc } } };
  t.after(() => { globalThis.window = previous; });
  assert.equal(Object.hasOwn(await parseDocumentRange(0, 0, 0, null, null, 'lightweight'), 'meta'), false);
  assert.ok((await parseDocumentRange(0, 0, 98, null, null, 'lightweight')).error);
});

test('listDocuments refreshes active document, document count, pages and margins on every call', t => {
  const previous = globalThis.window;
  const makeDoc = (DocID, Name, text, pages, ReadOnly = false) => ({
    DocID, Name, ReadOnly, Paragraphs: { Count: 1 }, Content: { Text: text },
    Tables: { Count: 0 }, InlineShapes: { Count: 0 }, Shapes: { Count: 0 },
    ComputeStatistics: () => pages,
    PageSetup: { TopMargin: 72, BottomMargin: 72, LeftMargin: 85.05, RightMargin: 56.7 },
  });
  const first = makeDoc(-31, 'first.docx', 'hello', 23, true);
  const second = makeDoc(72, 'second.docx', '', 1);
  let opened = [first, second];
  const app = {
    ActiveDocument: second,
    Documents: { get Count() { return opened.length; }, Item: i => opened[i - 1] },
  };
  globalThis.window = { Application: app };
  t.after(() => { globalThis.window = previous; });
  const margins = { top: 2.54, bottom: 2.54, left: 3, right: 2 };
  assert.deepEqual(listDocuments(), { count: 2, activeDocumentId: 72, documents: [
    { documentId: 72, documentName: 'second.docx', totalParas: 1, pageCount: 1, isReadOnly: false, isEmpty: true, pageMarginsCm: margins },
    { documentId: -31, documentName: 'first.docx', totalParas: 1, pageCount: 23, isReadOnly: true, isEmpty: false, pageMarginsCm: margins },
  ] });
  app.ActiveDocument = first;
  opened = [first];
  first.Paragraphs.Count = 2;
  first.PageSetup.LeftMargin = 72;
  first.ComputeStatistics = () => 24;
  const updated = listDocuments();
  assert.equal(updated.activeDocumentId, -31);
  assert.equal(updated.count, 1);
  assert.equal(updated.documents[0].totalParas, 2);
  assert.equal(updated.documents[0].pageCount, 24);
  assert.equal(updated.documents[0].pageMarginsCm.left, 2.54);
  opened = [];
  assert.deepEqual(listDocuments(), { count: 0, activeDocumentId: null, documents: [] });
});
