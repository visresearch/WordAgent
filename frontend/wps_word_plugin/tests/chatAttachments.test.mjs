import assert from 'node:assert/strict';
import { File } from 'node:buffer';
import test from 'node:test';
import { chatAttachmentInput, isImageAttachment } from '../../shared/js/chatAttachments.mjs';

function paste(clipboardData) {
  const added = [];
  let prevented = false;
  const input = {
    ...chatAttachmentInput.methods,
    $t: (key, values) => values?.files || key,
    $emit(event, files) {
      assert.equal(event, 'add-files');
      added.push(...files);
    }
  };
  input.handlePaste({ clipboardData, preventDefault() { prevented = true; } });
  return { added, prevented };
}

test('pasting images and documents adds each file once, alongside any accompanying text', () => {
  const first = new File(['first'], 'first.png', { type: 'image/png' });
  const second = new File(['second'], 'Diagram.WEBP');
  const files = [first, second, new File(['text'], 'note.txt', { type: 'text/plain' })];
  const clipboard = {
    files,
    items: files.map(file => ({ kind: 'file', getAsFile: () => file })),
    getData: () => ''
  };
  assert.deepEqual(paste(clipboard), { added: files, prevented: true });
  assert.deepEqual(paste({ ...clipboard, getData: () => 'caption' }), { added: files, prevented: false });
});

test('all upload extensions are accepted from clipboard items and offered by the file picker', () => {
  const extensions = 'png jpg jpeg gif webp bmp pdf docx txt md csv yml yaml ymal'.split(' ');
  const files = extensions.map(ext => new File(['contents'], '附件.' + ext.toUpperCase()));
  const items = files.map(file => ({ kind: 'file', getAsFile: () => file }));
  assert.deepEqual(paste({ items, getData: () => '' }), { added: files, prevented: true });
  assert.deepEqual(new Set(chatAttachmentInput.data().attachmentAccept.split(',')), new Set(extensions.map(ext => '.' + ext)));
});

test('a mixed paste keeps valid files and reports unsupported extensions', t => {
  const warnings = [];
  const previous = globalThis.alert;
  globalThis.alert = message => warnings.push(message);
  t.after(() => { if (previous === undefined) delete globalThis.alert; else globalThis.alert = previous; });
  const valid = new File(['a,b'], 'table.csv');
  const invalid = new File(['zip'], 'archive.zip');
  assert.deepEqual(paste({ files: [valid, invalid], getData: () => '' }), { added: [valid], prevented: true });
  assert.deepEqual(warnings, ['archive.zip']);
});

test('a clipboard-only screenshot gets an uploadable filename and retains its bytes', async () => {
  const screenshot = new File([Uint8Array.of(1, 2, 3)], '', { type: 'image/png' });
  const { added, prevented } = paste({
    items: [{ kind: 'string' }, { kind: 'file', getAsFile: () => screenshot }],
    getData: () => ''
  });
  assert.equal(prevented, true);
  assert.equal(added.length, 1);
  assert.match(added[0].name, /\.png$/);
  assert.deepEqual(await added[0].arrayBuffer(), await screenshot.arrayBuffer());
});

test('ordinary text paste retains native editing and old saved image metadata is recognized', () => {
  assert.deepEqual(paste({ items: [{ kind: 'string' }], getData: () => 'text' }), { added: [], prevented: false });
  assert.deepEqual(paste(null), { added: [], prevented: false });
  assert.equal(isImageAttachment({ filename: 'old.JPEG' }), true);
  assert.equal(isImageAttachment({ filename: 'notes.pdf' }), false);
});
