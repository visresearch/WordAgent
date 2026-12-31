import assert from 'node:assert/strict';
import test from 'node:test';

import { exportImageToTemp, generateDocxFromJSON, makeInlineImageRun } from '../src/components/js/docxJsonConverter.js';

test('inline image runs expose the complete cross-host shape', () => {
  assert.deepEqual(makeInlineImageRun({
    width: 319.7454528808594,
    height: 83.78181457519531,
    altText: '',
    url: '/tmp/logo.png'
  }), {
    type: 'inline',
    width: 319.7454528808594,
    height: 83.78181457519531,
    left: null,
    top: null,
    wrapType: null,
    altText: '',
    url: '/tmp/logo.png'
  });
});

test('capturing multiple pictures keeps the clipboard and selection intact and uses distinct files', t => {
  const previous = globalThis.window;
  t.after(() => { globalThis.window = previous; });
  const copy = t.mock.fn(), select = t.mock.fn(), save = t.mock.fn();
  globalThis.window = { __WENCE_TEMP_DIR__: '/project/temp', Application: { Selection: { Copy: copy } } };
  t.mock.method(Date, 'now', () => 100);
  const shape = { Select: select, SaveAsPicture: save };
  const first = exportImageToTemp(shape);
  const second = exportImageToTemp(shape);
  assert.equal(copy.mock.callCount(), 0);
  assert.equal(select.mock.callCount(), 0);
  assert.ok(first.saved && second.saved);
  assert.notEqual(first.url, second.url);
  assert.deepEqual(save.mock.calls.map(call => call.arguments[0]), [first.url, second.url]);
});

const logo = { url: 'template/12345678-1234-1234-1234-123456789abc/assets/1.png', altText: '校徽', width: 36 };

test('missing template images and unsupported new-table images stop WPS before it writes', t => {
  const previous = globalThis.window;
  t.after(() => { globalThis.window = previous; });
  const existsSync = t.mock.fn(() => false);
  globalThis.window = { __WENCE_TEMP_DIR__: '/project/temp', Application: { FileSystem: { existsSync } } };
  const doc = { Content: { Start: 0, End: 5 }, Range: t.mock.fn() };
  const title = { runs: [{ text: '标题' }] };
  const missing = generateDocxFromJSON({ paragraphs: [title, { runs: [logo] }] }, doc, 0);
  assert.match(missing.error, /图片文件不存在/);
  assert.equal(existsSync.mock.calls[0].arguments[0], '/project/' + logo.url);
  const table = { cells: [[{ paragraphs: [{ runs: [logo] }] }]] };
  const unsupported = generateDocxFromJSON({ paragraphs: [title, { tables: [table] }] }, doc, 0);
  assert.match(unsupported.error, /先建表/);
  assert.equal(doc.Range.mock.callCount(), 0);
});

test('a native image failure rolls back the inserted text and leaves the original unchanged', () => {
  let text = '原文\r';
  const doc = {
    get Content() { return { Start: 0, End: text.length }; },
    Range(start, end) {
      return {
        Font: {},
        set Text(value) { text = text.slice(0, start) + value + text.slice(end); },
        Delete() { this.Text = ''; }
      };
    },
    InlineShapes: { AddPicture() { throw new Error('invalid image'); } }
  };
  const result = generateDocxFromJSON({ paragraphs: [{ runs: [{ text: '前言' }] }, { runs: [logo] }] }, doc, 0);
  assert.match(result.error, /插入图片失败.*invalid image/);
  assert.equal(text, '原文\r');
});

test('WPS does not delete an unconfirmed range when the document changes during picture insertion', t => {
  const remove = t.mock.fn();
  const doc = {
    Content: { Start: 0, End: 8 },
    Range: () => ({ Delete: remove }),
    InlineShapes: { AddPicture() { doc.Content.End += 2; throw new Error('unexpected change'); } }
  };
  const result = generateDocxFromJSON({ paragraphs: [{ runs: [logo] }] }, doc, 0);
  assert.match(result.error, /请重新读取/);
  assert.equal(remove.mock.callCount(), 0);
});
