import assert from 'node:assert/strict';
import test from 'node:test';
import { readWordAttachment } from '../src/components/js/wordAttachment.js';
import { readFormulaRanges } from '../src/components/js/documentFormula.js';

const request = { path: 'uploads/' + 'a'.repeat(32) + '_报告.docx', requestId: '12345678-1234-1234-1234-123456789abc' };

for (const fail of [false, true]) {
  test('WPS opens only a temporary read-only attachment and cleans it up, failure=' + fail, async t => {
    const previous = globalThis.window;
    t.after(() => { globalThis.window = previous; });
    t.mock.method(globalThis, 'fetch', async () => new Response('opaque'));
    const selection = { Start: 2, End: 4, StoryType: 1 };
    const duplicate = { ...selection, Select: t.mock.fn(() => Object.assign(selection, { Start: 2, End: 4 })) };
    selection.Range = { Duplicate: duplicate };
    const active = {
      DocID: 1, Close: () => assert.fail('must not close active document'),
      Activate: t.mock.fn(() => { window.Application.ActiveDocument = active; })
    };
    const close = t.mock.fn(() => {
      window.Application.ActiveDocument = { DocID: 2 };
      selection.Start = selection.End = 0;
    });
    const remove = t.mock.fn();
    const write = t.mock.fn();
    const open = t.mock.fn(() => ({
      get Content() {
        if (fail) throw new Error('host read failed');
        return { Text: '正文\r单元格\r\u0007' };
      },
      Close: close
    }));
    globalThis.window = { Application: {
      ActiveDocument: active, Selection: selection,
      Documents: { Open: open }, Env: { GetTempPath: () => '/tmp' },
      FileSystem: { writeAsBinaryString: write, unlinkSync: remove }
    } };
    if (fail) await assert.rejects(readWordAttachment(request, () => true), /host read failed/);
    else assert.equal((await readWordAttachment(request, () => true)).attachmentText, '正文\n单元格\n');
    const path = '/tmp/wence-read-' + request.requestId + '.docx';
    assert.deepEqual(write.mock.calls[0].arguments, [path, 'opaque']);
    assert.deepEqual(open.mock.calls[0].arguments.slice(0, 4), [path, false, true, false]);
    assert.equal(open.mock.calls[0].arguments[11], false);
    assert.deepEqual(close.mock.calls[0].arguments, [0]);
    assert.deepEqual(remove.mock.calls[0].arguments, [path]);
    assert.equal(window.Application.ActiveDocument, active);
    assert.deepEqual([selection.Start, selection.End], [2, 4]);
    assert.equal(duplicate.Select.mock.callCount(), 1);
  });
}

test('WPS never reads or closes the active document when Open returns the same document ID', async t => {
  const previous = globalThis.window;
  t.after(() => { globalThis.window = previous; });
  t.mock.method(globalThis, 'fetch', async () => new Response('opaque'));
  const remove = t.mock.fn();
  const close = t.mock.fn();
  const content = t.mock.fn();
  globalThis.window = { Application: {
    ActiveDocument: { DocID: 9 }, Env: { GetTempPath: () => '/tmp' },
    Documents: { Open: () => ({ DocID: 9, Close: close, get Content() { return content(); } }) },
    FileSystem: { writeAsBinaryString() {}, unlinkSync: remove }
  } };
  await assert.rejects(readWordAttachment(request, () => true), /独立打开/);
  assert.equal(content.mock.callCount(), 0);
  assert.equal(close.mock.callCount(), 0);
  assert.equal(remove.mock.callCount(), 1);
});

test('WPS reads only the native equation range without using markup or modifying the formula', t => {
  const raw = t.mock.fn(() => { throw new Error('no raw reads'); });
  const math = { Start: 1, End: 5, Text: 'x²+1', ExportFragment: raw, XML: raw };
  Object.defineProperty(math, 'WordOpenXML', { get: raw });
  const input = { OMaths: { Count: 1, Item: () => ({ Range: math, Linearize: raw }) } };
  assert.deepEqual(readFormulaRanges(input), [
    { start: 1, end: 5, run: { text: 'x²+1', isFormula: true, formulaFormat: 'text' } }
  ]);
  assert.equal(raw.mock.callCount(), 0);
});
