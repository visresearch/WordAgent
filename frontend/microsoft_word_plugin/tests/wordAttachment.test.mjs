import assert from 'node:assert/strict';
import test from 'node:test';
import { readWordAttachment } from '../src/components/js/wordAttachment.js';

const path = 'uploads/' + 'a'.repeat(32) + '_报告.docx';

function host(t, supported = true) {
  const previous = { Word: globalThis.Word, Office: globalThis.Office };
  t.after(() => Object.assign(globalThis, previous));
  globalThis.Office = { context: { requirements: { isSetSupported: () => supported } } };
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response('opaque'));
  const paragraphs = { load: t.mock.fn(), items: [{ text: '正文' }, { text: '单元格' }] };
  const createDocument = t.mock.fn(() => ({ body: { paragraphs }, open: () => assert.fail('must not activate') }));
  globalThis.Word = { run: fn => fn({ application: { createDocument }, async sync() {} }) };
  return { createDocument, fetch, paragraphs };
}

test('uploaded Word file is passed unchanged to Word and read in a hidden document', async t => {
  const h = host(t);
  const result = await readWordAttachment({ path }, () => true);
  assert.equal(result.attachmentText, '正文\n单元格');
  assert.equal(h.createDocument.mock.calls[0].arguments[0], btoa('opaque'));
  assert.equal(h.paragraphs.load.mock.calls[0].arguments[0], 'items/text');
  assert.ok(h.fetch.mock.calls[0].arguments[0].endsWith(encodeURIComponent(path)));
});

test('never opens template originals, paths outside uploads or cancelled requests', async t => {
  const h = host(t);
  for (const invalid of ['template/id/original.docx', 'uploads/../original.docx', path + '.exe']) {
    await assert.rejects(readWordAttachment({ path: invalid }, () => true), /路径/);
  }
  await assert.rejects(readWordAttachment({ path }, () => false), /停止/);
  assert.equal(h.fetch.mock.callCount(), 0);
  assert.equal(h.createDocument.mock.callCount(), 0);
});

test('unsupported hidden documents do not trigger a download', async t => {
  const h = host(t, false);
  await assert.rejects(readWordAttachment({ path }, () => true), /read_document/);
  assert.equal(h.fetch.mock.callCount(), 0);
});
