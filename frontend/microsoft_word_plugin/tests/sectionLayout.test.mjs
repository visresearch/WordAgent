import assert from 'node:assert/strict';
import test from 'node:test';
import api from '../src/components/js/api.js';
import { handleSectionLayout } from '../src/components/js/sectionLayout.js';

function host(t, linked = false) {
  const requests = [], changes = [];
  const body = { clear() { changes.push('clear'); }, insertText(value, location) { changes.push([value, location]); },
    getRange() { return { insertField(where, type) { changes.push([where, type]); } }; },
    paragraphs: { load() {}, items: [{}] } };
  const sections = { load() {}, items: [{ getFooter(variant) { changes.push(variant); return body; } }] };
  const previous = { Word: globalThis.Word, Office: globalThis.Office, fetch: globalThis.fetch };
  t.after(() => Object.assign(globalThis, previous));
  globalThis.Word = { run: async cb => cb({ document: { sections }, sync: async () => {} }) };
  globalThis.Office = { context: { requirements: { isSetSupported: () => true }, document: {
    getFileAsync(_type, _opts, cb) { cb({ status: 'succeeded', value: { size: 2, sliceCount: 1, closeAsync() {},
      getSliceAsync(_i, done) { done({ status: 'succeeded', value: { data: [80, 75] } }); } } }); }
  } } };
  globalThis.fetch = async (_url, { body: form }) => {
    requests.push(form.get('edit'));
    if (form.has('edit')) return new Response(new Uint8Array([80, 75]));
    return Response.json({ sections: [{ footer: { default: { linkedToPrevious: linked } } }] });
  };
  return { changes, requests, body };
}

test('Word replaces plain footer text without clearing the original first', async t => {
  const h = host(t);
  const result = await handleSectionLayout({ type: 'set_section_layout', docId: 0, settings: [
    { section: 1, stories: [{ kind: 'footer', text: '内部测试稿', alignment: 'center' }] }
  ] });
  assert.equal(result.layoutResult.destination, 'current');
  assert.deepEqual(h.changes, ['Primary', ['内部测试稿', 'Replace']]);
  assert.equal(h.body.paragraphs.items[0].alignment, 'Centered');
});

test('Word sends all edits to one copy when any story contains a field', async t => {
  const h = host(t);
  const opened = t.mock.method(api, 'createDocument', async () => ({ success: true }));
  const settings = [{ section: 1, stories: [
    { kind: 'footer', text: '第 {PAGE} 页 共 {SECTIONPAGES} 页', alignment: 'center' },
    { kind: 'header', text: '原件必须保留原来的页眉' }
  ] }];
  const r = await handleSectionLayout({ type: 'set_section_layout', docId: 0, settings });
  assert.equal(r.layoutResult.destination, 'newDocument');
  assert.equal(opened.mock.callCount(), 1);
  assert.deepEqual(JSON.parse(h.requests.at(-1)), settings);
  assert.deepEqual(h.changes, []);
});

test('a failed field write cannot clear any part of the original footer', async t => {
  const h = host(t);
  t.mock.method(api, 'createDocument', async () => ({ success: false, error: 'GeneralException' }));
  for (const text of ['{PAGE}', '第 {NUMPAGES} 页', '{SECTIONPAGES}', '{TITLE}']) {
    const settings = [{ section: 1, stories: [{ kind: 'footer', text }] }];
    await assert.rejects(handleSectionLayout({ type: 'set_section_layout', settings }), /GeneralException/);
    assert.deepEqual(h.changes, []);
  }
});

test('Word applies advanced layout to one independent copy; cancellation cannot open it', async t => {
  const h = host(t, true);
  const opened = t.mock.method(api, 'createDocument', async () => ({ success: true }));
  const settings = [{ section: 1, pageFormat: 'upperRoman', pageStart: 1 }];
  const req = { type: 'set_section_layout', settings };
  await assert.rejects(handleSectionLayout(req, () => false), /停止/);
  assert.equal(opened.mock.callCount(), 0);
  assert.equal((await handleSectionLayout(req)).layoutResult.destination, 'newDocument');
  assert.deepEqual(JSON.parse(h.requests.at(-1)), settings);
  assert.equal(opened.mock.calls[0].arguments[0], 'UEs=');
  assert.deepEqual(h.changes, []);
});
