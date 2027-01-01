import assert from 'node:assert/strict';
import test from 'node:test';
import { captureWpsDocument } from '../src/components/js/documentFiles.js';
import { templateSnapshotText } from '../../shared/js/documentTemplates.mjs';

const requestId = '12345678-1234-1234-1234-123456789abc';
const bytes = Uint8Array.of(0x50, 0x4b, 3, 4, 1, 2, 3);
const temp = '/tmp/wence-template-' + requestId + '.docx';

test('DOC text previews preserve table order across empty and merged cells', () => {
  const paragraph = text => ({ runs: [{ text }] });
  const snapshot = { paragraphs: [
    paragraph('上文'),
    { tables: [{ cells: [
      [{ paragraphs: [paragraph('姓名'), paragraph('部门')] }, { rowSpan: 0, colSpan: 0 }],
      [{ cStyle: 'cS_1' }, { text: '研发部' }]
    ] }] },
    { runs: [{ text: '公式 ' }, { formula: 'x^2' }, { altText: '示意图' }] }
  ] };
  assert.equal(templateSnapshotText(snapshot), '上文\n姓名 部门  \n  研发部\n公式 x^2示意图');
});

function fixture(t, properties = {}) {
  const doc = {
    Name: '云端报告.docx', FullName: 'https://www.kdocs.cn/l/example.docx', Path: 'https://www.kdocs.cn/l',
    Saved: true,
    Save: () => assert.fail('Original must not be saved'),
    SaveAs: () => assert.fail('Original must not be renamed'),
    Close: () => assert.fail('Original must remain open'),
    ...properties
  };
  const read = t.mock.fn(path => {
    assert.equal(path, temp);
    return bytes.buffer;
  });
  const remove = t.mock.fn();
  const app = { Env: { GetTempPath: () => '/tmp/' }, FileSystem: { ReadFileAsArrayBuffer: read, unlinkSync: remove } };
  return { app, doc, read, remove };
}

test('cloud document is captured with SaveCopyAs and its temporary file is always removed', async t => {
  const { app, doc, read, remove } = fixture(t);
  doc.SaveCopyAs = t.mock.fn();
  const original = doc.FullName;
  const result = await captureWpsDocument(app, doc, requestId, 'Fallback');
  assert.deepEqual(doc.SaveCopyAs.mock.calls[0].arguments, [temp, 12, false, '', false]);
  assert.deepEqual(read.mock.calls[0].arguments, [temp]);
  assert.deepEqual(remove.mock.calls[0].arguments, [temp]);
  assert.equal(doc.FullName, original);
  assert.equal(doc.Saved, true);
  assert.equal(result.name, '云端报告.docx');
  assert.deepEqual(new Uint8Array(await result.file.arrayBuffer()), bytes);
});

test('unsaved local documents and inaccessible local-looking cloud paths export the live copy', async t => {
  for (const saved of [false, true]) {
    const { app, doc, remove } = fixture(t, {
      FullName: 'C:\\Cloud\\报告.docx', Path: 'C:\\Cloud', Saved: saved
    });
    const read = t.mock.fn(path => {
      if (path === doc.FullName) throw new Error('Cloud stub');
      assert.equal(path, temp);
      return bytes.buffer;
    });
    app.FileSystem.ReadFileAsArrayBuffer = read;
    doc.SaveCopyAs = t.mock.fn();
    const result = await captureWpsDocument(app, doc, requestId, 'Fallback');
    assert.equal(result.name, doc.Name);
    assert.equal(read.mock.callCount(), saved ? 2 : 1);
    assert.equal(doc.SaveCopyAs.mock.callCount(), 1);
    assert.equal(remove.mock.callCount(), 1);
    assert.equal(doc.Saved, saved);
  }
});

test('saved local Word files retain their original bytes without performing an export', async t => {
  const { app, doc, remove } = fixture(t, { FullName: 'C:\\Docs\\报告.docx', Path: 'C:\\Docs' });
  app.FileSystem.ReadFileAsArrayBuffer = path => { assert.equal(path, doc.FullName); return bytes; };
  doc.SaveCopyAs = () => assert.fail('No need to export');
  const result = await captureWpsDocument(app, doc, requestId, 'Fallback');
  assert.deepEqual(new Uint8Array(await result.file.arrayBuffer()), bytes);
  assert.equal(remove.mock.callCount(), 0);
});

test('autosaved cloud documents with a local cache still use the live export', async t => {
  const { app, doc, read } = fixture(t, {
    FullName: 'C:\\Cloud\\cache.docx', Path: 'C:\\Cloud', IsInAutosave: true
  });
  doc.SaveCopyAs = t.mock.fn();
  await captureWpsDocument(app, doc, requestId, 'Fallback');
  assert.deepEqual(read.mock.calls[0].arguments, [temp]);
  assert.equal(doc.SaveCopyAs.mock.callCount(), 1);
});

test('a no-op SaveCopyAs falls back to the entire live range and trims only the extra mark on the copy', async t => {
  const { app, doc, remove } = fixture(t, {
    DocID: 1, Saved: false, TrackRevisions: true, SaveCopyAs: t.mock.fn(), Paragraphs: { Count: 2 },
    Content: { Text: '未保存\r\r', ExportFragment: t.mock.fn() }
  });
  const copy = {
    FullName: temp, DocID: 2, Content: { Text: doc.Content.Text + '\r' },
    TrackRevisions: false, Saved: false,
    Paragraphs: {
      Count: 3,
      Item(index) {
        assert.equal(index, 3);
        return { Range: { Delete() {
          assert.equal(copy.TrackRevisions, false);
          copy.Content.Text = copy.Content.Text.slice(0, -1);
          copy.Paragraphs.Count--;
        } } };
      }
    },
    Save() {
      assert.equal(copy.TrackRevisions, true);
      copy.Saved = true;
    },
    Close: t.mock.fn()
  };
  app.ActiveDocument = doc;
  app.Documents = { Open: t.mock.fn(() => copy) };
  app.FileSystem.ReadFileAsArrayBuffer = () => copy.Saved ? bytes : new Uint8Array();
  const result = await captureWpsDocument(app, doc, requestId, 'Fallback');
  assert.deepEqual(doc.Content.ExportFragment.mock.calls[0].arguments, [temp, 12]);
  assert.deepEqual(app.Documents.Open.mock.calls[0].arguments.slice(0, 4), [temp, false, false, false]);
  assert.equal(app.Documents.Open.mock.calls[0].arguments[11], false);
  assert.equal(copy.Content.Text, '未保存\r\r');
  assert.equal(doc.Saved, false);
  assert.deepEqual(new Uint8Array(await result.file.arrayBuffer()), bytes);
  assert.deepEqual(copy.Close.mock.calls[0].arguments, [0]);
  assert.deepEqual(remove.mock.calls[0].arguments, [temp]);
});

for (const mode of ['incomplete', 'source']) {
  test('unsaved template export refuses an unsafe copy: ' + mode, async t => {
    t.mock.method(console, 'warn', () => {});
    const { app, doc, remove } = fixture(t, {
      DocID: 1, Saved: false, Content: { Text: '完整正文\r', ExportFragment() {} },
      InlineShapes: { Count: 1 }
    });
    const copy = {
      FullName: temp, DocID: mode === 'source' ? 1 : 2, Content: { Text: doc.Content.Text },
      InlineShapes: { Count: 0 }, Save: t.mock.fn(), Close: t.mock.fn()
    };
    app.ActiveDocument = { DocID: 3 };
    app.Documents = { Open: () => copy };
    await assert.rejects(captureWpsDocument(app, doc, requestId, 'Fallback'), /完整副本/);
    assert.equal(copy.Save.mock.callCount(), 0);
    assert.equal(copy.Close.mock.callCount(), mode === 'source' ? 0 : 1);
    assert.equal(remove.mock.callCount(), 1);
  });
}

test('unsupported native exports never read document XML', async t => {
  const { app, doc, remove } = fixture(t, { SaveCopyAs() { throw new Error('unsupported'); } });
  t.mock.method(console, 'warn', () => {});
  const raw = t.mock.fn(() => { throw new Error('no raw document access'); });
  Object.defineProperty(doc, 'WordOpenXML', { get: raw });
  await assert.rejects(captureWpsDocument(app, doc, requestId, 'Fallback'), /完整副本/);
  assert.equal(raw.mock.callCount(), 0);
  assert.equal(remove.mock.callCount(), 1);
});

test('cancelled or unsupported captures never modify the source or leave temporary files', async t => {
  const { app, doc, read, remove } = fixture(t, { SaveCopyAs() { throw new Error('unsupported'); } });
  t.mock.method(console, 'warn', () => {});
  await assert.rejects(captureWpsDocument(app, doc, requestId, 'Fallback', () => false), /已停止/);
  assert.equal(remove.mock.callCount(), 0);
  await assert.rejects(captureWpsDocument(app, doc, requestId, 'Fallback'), /完整副本/);
  assert.equal(remove.mock.callCount(), 1);
  assert.equal(read.mock.callCount(), 0);
});
