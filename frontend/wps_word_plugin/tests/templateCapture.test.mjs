import assert from 'node:assert/strict';
import test from 'node:test';
import { captureWpsDocument } from '../src/components/js/documentFiles.js';
import { archiveDocumentTemplate } from '../../shared/js/documentTemplates.mjs';

const requestId = '12345678-1234-1234-1234-123456789abc';
const bytes = Uint8Array.of(0x50, 0x4b, 3, 4, 1, 2, 3);
const temp = '/tmp/wence-template-' + requestId + '.docx';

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

test('when native copy fails, full Flat OPC export is uploaded for lossless DOCX packaging', async t => {
  const xml = '<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage"/>';
  const { app, doc, remove } = fixture(t, {
    WordOpenXML: '<?xml version="1.0" encoding="UTF-16"?>' + xml,
    SaveCopyAs() { throw new Error('unsupported'); }
  });
  t.mock.method(console, 'warn', () => {});
  const result = await captureWpsDocument(app, doc, requestId, 'Fallback');
  assert.equal(result.format, 'flat-opc');
  assert.equal(await result.file.text(), xml);
  assert.equal(remove.mock.callCount(), 1);
  t.mock.method(globalThis, 'fetch', async (url, { body }) => {
    assert.equal(url, 'http://localhost:3880/api/templates');
    assert.equal(body.get('original_format'), 'flat-opc');
    assert.equal(body.get('original').name, '云端报告.docx');
    assert.equal(await body.get('original').text(), xml);
    return new Response('{}', { status: 200 });
  });
  await archiveDocumentTemplate('http://localhost:3880', { requestId, name: '模板', instructions: '说明' }, {
    ...result, document: { paragraphs: [] }
  });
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
