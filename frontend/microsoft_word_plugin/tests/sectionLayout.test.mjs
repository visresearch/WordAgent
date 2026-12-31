import assert from 'node:assert/strict';
import test from 'node:test';
import { handleSectionLayout } from '../src/components/js/sectionLayout.js';

function host(t, { count = 1, fail = false, desktop = true } = {}) {
  const changes = [], staged = [];
  const collection = items => ({ items, load() {} });
  const section = target => {
    const paragraph = { text: '第 3 页 共 19 页', alignment: 'Centered', fields: collection([{ code: ' PAGE ' }]) };
    const story = {
      clear() { target.push('clear'); },
      insertText(value, location) { target.push([value, location]); },
      getRange() { return { insertField(where, type) {
        if (fail) throw new Error('GeneralException');
        target.push([where, type]);
      } }; },
      paragraphs: collection([paragraph]), inlinePictures: collection([]),
    };
    return {
      getHeader() { return story; }, getFooter() { return story; },
      pageSetup: { load() {}, differentFirstPageHeaderFooter: true, oddAndEvenPagesHeaderFooter: false }
    };
  };
  const active = collection(Array.from({ length: count }, () => section(changes)));
  const opened = t.mock.fn();
  const createDocument = t.mock.fn(() => ({ sections: collection([section(staged)]), open: opened }));
  const previous = { Word: globalThis.Word, Office: globalThis.Office, fetch: globalThis.fetch };
  t.after(() => Object.assign(globalThis, previous));
  globalThis.Word = { run: async cb => cb({ document: { sections: active }, application: { createDocument }, async sync() {} }) };
  const getFileAsync = t.mock.fn((_type, _opts, cb) => cb({ status: 'succeeded', value: {
    size: 2, sliceCount: 1, closeAsync() {},
    getSliceAsync(_i, done) { done({ status: 'succeeded', value: { data: [80, 75] } }); }
  } }));
  globalThis.Office = { context: { requirements: { isSetSupported: () => desktop }, document: { getFileAsync } } };
  globalThis.fetch = () => assert.fail('do not send a native document to a layout service');
  return { active, changes, staged, getFileAsync, createDocument, opened };
}

test('reads native field codes separately from the displayed text without exporting the document', async t => {
  const h = host(t, { count: 2 });
  const { layoutResult } = await handleSectionLayout({ type: 'read_section_layout', docId: 0 });
  assert.deepEqual(layoutResult.sections[0].footer.default.paragraphs,
    [{ text: '第 3 页 共 19 页', alignment: 'center', fields: ['PAGE'] }]);
  assert.equal(layoutResult.sections[0].differentFirstPage, true);
  assert.equal(layoutResult.sections[1].header.first.linkedToPrevious, null);
  assert.equal(layoutResult.sections[1].pageStart, null);
  assert.equal(h.getFileAsync.mock.callCount(), 0);
});

test('Word replaces plain footer text without clearing the original first', async t => {
  const h = host(t);
  const result = await handleSectionLayout({ type: 'set_section_layout', docId: 0, settings: [
    { section: 1, stories: [{ kind: 'footer', text: '内部测试稿', alignment: 'center' }] }
  ] });
  assert.equal(result.layoutResult.destination, 'current');
  assert.deepEqual(h.changes, [['内部测试稿', 'Replace']]);
  assert.equal(h.active.items[0].getFooter().paragraphs.items[0].alignment, 'Centered');
  assert.equal(h.getFileAsync.mock.callCount(), 0);
});

test('Word stages every edit in a single hidden copy when any story contains a field', async t => {
  const h = host(t);
  const settings = [{ section: 1, stories: [
    { kind: 'footer', text: '第 {PAGE} 页 共 {SECTIONPAGES} 页', alignment: 'center' },
    { kind: 'header', text: '原件必须保留原来的页眉' }
  ] }];
  const result = await handleSectionLayout({ type: 'set_section_layout', docId: 0, settings });
  assert.equal(result.layoutResult.destination, 'newDocument');
  assert.equal(h.opened.mock.callCount(), 1);
  assert.equal(h.createDocument.mock.callCount(), 1);
  assert.equal(h.createDocument.mock.calls[0].arguments[0], 'UEs=');
  assert.deepEqual(h.staged, ['clear', ['第 ', 'End'], ['End', 'Page'], [' 页 共 ', 'End'],
    ['End', 'SectionPages'], [' 页', 'End'], ['原件必须保留原来的页眉', 'Replace']]);
  assert.deepEqual(h.changes, []);
});

test('a failed field write cannot clear any part of the original footer or open the staged copy', async t => {
  const h = host(t, { fail: true });
  for (const text of ['{PAGE}', '第 {NUMPAGES} 页', '{SECTIONPAGES}', '{TITLE}']) {
    const settings = [{ section: 1, stories: [{ kind: 'footer', text }] }];
    await assert.rejects(handleSectionLayout({ type: 'set_section_layout', settings }), /GeneralException/);
    assert.deepEqual(h.changes, []);
    assert.equal(h.opened.mock.callCount(), 0);
  }
});

test('cancellation and unsupported settings fail before any write or export', async t => {
  const h = host(t, { count: 2, desktop: false });
  const req = { type: 'set_section_layout', settings: [{ section: 1, pageFormat: 'upperRoman', pageStart: 1 }] };
  await assert.rejects(handleSectionLayout(req, () => false), /停止/);
  await assert.rejects(handleSectionLayout(req), /起始页码/);
  await assert.rejects(handleSectionLayout({ ...req, settings: [
    { section: 1, stories: [{ kind: 'header', text: 'new' }] },
    { section: 2, stories: [{ kind: 'footer', text: 'linked?' }] }
  ] }), /链接/);
  await assert.rejects(handleSectionLayout({ ...req, settings: [
    { section: 1, stories: [{ kind: 'footer', text: '{PAGE}' }] }
  ] }), /动态域/);
  assert.equal(h.getFileAsync.mock.callCount(), 0);
  assert.deepEqual(h.changes, []);
});
