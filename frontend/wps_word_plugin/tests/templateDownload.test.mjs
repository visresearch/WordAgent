import assert from 'node:assert/strict';
import { win32 } from 'node:path';
import test from 'node:test';
import { downloadTemplateCopy } from '../src/components/js/templateDocuments.js';

const url = 'http://localhost:3880/api/templates/example/file';
const name = '模板.docx';
const path = '/downloads/' + name;

function picker(t, result, directory = '/downloads', selectedPath = path) {
  const dialog = {
    Filters: { Count: 2, Item: i => ({ Extensions: i === 1 ? '*.doc' : '*.docx' }) },
    Show: () => result,
    SelectedItems: { Item: () => selectedPath }
  };
  const write = t.mock.fn(() => true);
  globalThis.window = { Application: {
    FileDialog: () => dialog,
    Env: { GetDownloadPath: () => directory },
    FileSystem: { writeAsBinaryString: write }
  } };
  t.after(() => { delete globalThis.window; });
  return { dialog, write };
}

test('a WPS download writes the original bytes to the path chosen in Save As', async t => {
  const { dialog, write } = picker(t, -1);
  const bytes = Uint8Array.of(0, 13, 128, 255);
  t.mock.method(globalThis, 'fetch', async () => new Response(bytes));
  assert.equal(await downloadTemplateCopy(url, name, '下载文档副本'), path);
  assert.equal(dialog.InitialFileName, path);
  assert.equal(dialog.FilterIndex, 2);
  assert.equal(write.mock.callCount(), 1);
  assert.deepEqual(write.mock.calls[0].arguments, [path, String.fromCharCode(...bytes)]);
});

for (const directory of ['C:\\Users\\张三\\Downloads', 'D:\\', '\\\\server\\共享下载\\']) {
  test(`WPS suggests a Windows filename in ${directory} and respects the selected destination`, async t => {
    const selectedPath = 'E:\\报告\\最终副本.docx';
    const { dialog, write } = picker(t, -1, directory, selectedPath);
    const bytes = Uint8Array.of(0, 13, 128, 255);
    t.mock.method(globalThis, 'fetch', async () => new Response(bytes));

    assert.equal(await downloadTemplateCopy(url, name, '下载文档副本'), selectedPath);
    assert.equal(dialog.InitialFileName, win32.join(directory, name));
    assert.deepEqual(write.mock.calls[0].arguments, [selectedPath, String.fromCharCode(...bytes)]);
  });
}

test('cancelling Save As does not fetch or write a file', async t => {
  const { write } = picker(t, 0);
  const fetch = t.mock.method(globalThis, 'fetch', () => assert.fail('Unexpected download'));
  await downloadTemplateCopy(url, name, '下载文档副本');
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal(write.mock.callCount(), 0);
});

test('a failed download leaves the selected file untouched', async t => {
  const { write } = picker(t, -1);
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 404 }));
  await assert.rejects(downloadTemplateCopy(url, name, '下载文档副本'), /HTTP 404/);
  assert.equal(write.mock.callCount(), 0);
});
