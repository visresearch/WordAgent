import assert from 'node:assert/strict';
import test from 'node:test';
import { exportImageToTemp, generateDocxFromJSON } from '../src/components/js/docxJsonConverter.js';

const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l1cAAAAASUVORK5CYII=';
const picture = () => ({
  load() {}, width: 120, height: 80, altTextTitle: 'Document picture',
  getBase64ImageSrc: () => ({ value: png })
});

test('a failed image aborts the whole generation before Word receives any paragraph', async t => {
  const word = globalThis.Word;
  t.after(() => { globalThis.Word = word; });
  let writes = 0;
  globalThis.Word = { run() { writes++; } };
  const missing = { url: 'https://localhost:3000/assets/missing.png' };
  const response = t.mock.method(globalThis, 'fetch', async () => new Response('', { status: 404 }));
  for (const runs of [[missing], [{ text: '图前' }, missing, { text: '图后' }]]) {
    const result = await generateDocxFromJSON({ paragraphs: [{ runs: [{ text: '先写的段落' }] }, { runs }] }, 0);
    assert.equal(result.success, false);
    assert.match(result.error, /图片加载失败.*404/);
  }
  response.mock.mockImplementation(async () => new Response(new Uint8Array()));
  const empty = await generateDocxFromJSON({ paragraphs: [{ runs: [missing] }] }, 0);
  assert.match(empty.error, /图片内容为空/);
  const malformed = await generateDocxFromJSON({ paragraphs: [{ runs: [{ url: 'data:image/png;base64,%%%' }] }] }, 0);
  assert.equal(malformed.success, false);
  assert.equal(writes, 0);
});

test('Word exports image bytes only to the local image endpoint and returns a temp path', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'https://localhost:3000/api/chat/image');
    assert.equal(options.method, 'POST');
    const file = options.body.get('file');
    assert.equal(file.type, 'image/png');
    assert.deepEqual(Buffer.from(await file.arrayBuffer()), Buffer.from(png, 'base64'));
    return { ok: true, json: async () => ({ saved: true, url: 'F:/wence_data/project/temp/image.png' }) };
  });
  const result = await exportImageToTemp(picture(), { sync: async () => {} });
  assert.deepEqual(result, {
    saved: true, url: 'F:/wence_data/project/temp/image.png', width: 120, height: 80, altText: 'Document picture'
  });
  assert.equal(JSON.stringify(result).includes(png), false);
});

for (const response of [
  { ok: false, status: 500 },
  { ok: true, json: async () => ({ saved: true, url: `data:image/png;base64,${png}` }) },
  { ok: true, json: async () => ({ saved: false }) }
]) {
  test('image export failure never falls back to embedding image data', async t => {
    t.mock.method(console, 'warn', () => {});
    t.mock.method(globalThis, 'fetch', async () => response);
    assert.deepEqual(await exportImageToTemp(picture(), { sync: async () => {} }), { saved: false });
  });
}
