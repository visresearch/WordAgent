import assert from 'node:assert/strict';
import { File } from 'node:buffer';
import test from 'node:test';
import { chatAttachmentInput, clipboardImages, isImageAttachment } from '../../shared/js/chatAttachments.mjs';

function paste(clipboardData) {
  const added = [];
  let prevented = false;
  const input = {
    ...chatAttachmentInput.methods,
    $emit(event, files) {
      assert.equal(event, 'add-files');
      added.push(...files);
    }
  };
  input.handlePaste({ clipboardData, preventDefault() { prevented = true; } });
  return { added, prevented };
}

test('pasting multiple images adds each file once, alongside any accompanying text', () => {
  const first = new File(['first'], 'first.png', { type: 'image/png' });
  const second = new File(['second'], 'Diagram.WEBP');
  const files = [first, second, new File(['text'], 'note.txt', { type: 'text/plain' })];
  const clipboard = {
    files,
    items: files.map(file => ({ kind: 'file', getAsFile: () => file })),
    getData: () => ''
  };
  assert.deepEqual(paste(clipboard), { added: [first, second], prevented: true });
  assert.deepEqual(paste({ ...clipboard, getData: () => 'caption' }), { added: [first, second], prevented: false });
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
  assert.deepEqual(clipboardImages(null), []);
  assert.equal(isImageAttachment({ filename: 'old.JPEG' }), true);
  assert.equal(isImageAttachment({ filename: 'notes.pdf' }), false);
});
