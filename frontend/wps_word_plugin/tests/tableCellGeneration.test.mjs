import assert from 'node:assert/strict';
import test from 'node:test';
import { generateDocxFromJSON } from '../src/components/js/docxJsonConverter.js';

// A native cell's final paragraph owns its end-of-cell mark. WPS exposes
// that mark as either one or two native range positions on different hosts.
function fixture({ compact = false, middle = false } = {}) {
  const paragraphs = [];
  let id = 100;
  let writes = 0;
  const units = text => compact && text.endsWith('\r\u0007')
    ? [...text.slice(0, -2).split(''), '\r\u0007'] : text.split('');
  const collection = items => ({ Count: items.length, Item: i => items[i - 1] });
  const cell = () => ({
    Width: 200,
    get Range() {
      const own = paragraphs.filter(p => p.cell === this);
      return { Start: own[0].Range.Start, End: own.at(-1).Range.End };
    }
  });
  const a = cell(), b = cell();
  function paragraph(text, owner, style = 'original', format = { FirstLineIndent: 12 }) {
    const p = {
      ParaID: id++, text, cell: owner, Style: style, Format: { ...format },
      get Range() {
        const start = paragraphs.slice(0, paragraphs.indexOf(p))
          .reduce((n, item) => n + units(item.text).length, 0);
        return {
          Start: start, End: start + units(p.text).length, Text: p.text,
          Cells: collection(owner ? [owner] : []),
          Information: code => code === 12 ? Boolean(owner) : 1
        };
      }
    };
    return p;
  }
  const before = paragraph('before\r', null);
  const anchor = paragraph(middle ? 'anchor\r' : 'anchor\r\u0007', a);
  const existing = middle ? paragraph('existing\r\u0007', a) : null;
  const neighbor = paragraph('neighbor\r\u0007', b);
  const after = paragraph('after\r', null);
  paragraphs.push(before, anchor, ...(existing ? [existing] : []), neighbor, after);
  const table = {
    get Range() {
      return { Start: a.Range.Start, End: b.Range.End, Cells: collection([a, b]) };
    }
  };
  const allUnits = () => paragraphs.flatMap(p => units(p.text));
  const locate = pos => paragraphs.find(p => p.Range.Start <= pos && pos < p.Range.End);
  const doc = {
    Tables: collection([table]),
    get Content() {
      return { Start: 0, End: allUnits().length, Text: allUnits().join(''), Tables: this.Tables };
    },
    Paragraphs: { get Count() { return paragraphs.length; }, Item: i => paragraphs[i - 1] },
    Range(start, end) {
      return {
        Start: start, End: end, Font: {}, Select() {},
        Information: code => code === 12 ? Boolean(locate(start)?.cell) : 1,
        Paragraphs: { Item: () => locate(start) },
        get Text() { return allUnits().slice(start, end).join(''); },
        set Text(value) {
          assert.equal(start, end);
          writes++;
          const p = locate(start);
          assert.ok(p, 'native position must belong to a paragraph');
          const offset = start - p.Range.Start;
          const original = units(p.text);
          const combined = original.slice(0, offset).join('') + value + original.slice(offset).join('');
          const segments = combined.match(/[^\r]*\r(?:\u0007)?/g);
          assert.equal(segments.join(''), combined, 'do not split the cell terminator');
          const newParagraphs = segments.slice(0, -1).map(text => paragraph(text, p.cell, p.Style, p.Format));
          p.text = segments.at(-1);
          paragraphs.splice(paragraphs.indexOf(p), 1, ...newParagraphs, p);
        }
      };
    }
  };
  return { doc, paragraphs, a, b, before, anchor, existing, neighbor, after, get writes() { return writes; } };
}

const title = ['center', 18, 0, 0, 0, 0, 0, 'title', 0];
const body = ['left', 18, 0, 0, 24, 0, 0, 'body', 0];
const blocks = [
  { pStyle: title, runs: [{ text: 'Heading' }] },
  { pStyle: body, runs: [{ text: 'First' }, { text: ' sentence' }] },
  { pStyle: body, runs: [] }
];

for (const compact of [false, true]) {
  test(`append multiple styled paragraphs to the final paragraph of a cell (compact=${compact})`, () => {
    const f = fixture({ compact });
    const result = generateDocxFromJSON({ paragraphs: blocks }, f.doc, f.anchor.ParaID);
    assert.equal(result.success, true, result.error);
    const own = f.paragraphs.filter(p => p.cell === f.a);
    assert.deepEqual(own.map(p => p.text), ['anchor\r', 'Heading\r', 'First sentence\r', '\r\u0007']);
    assert.deepEqual(own.map(p => p.Style), ['original', 'title', 'body', 'body']);
    assert.equal(own[2].Format.FirstLineIndent, 24);
    assert.equal(result.lastParagraph.paraID, own.at(-1).ParaID);
    assert.equal(result.nextInsertScope, 'after_paragraph');
    assert.equal(f.neighbor.text, 'neighbor\r\u0007');
    assert.equal(f.after.text, 'after\r');
    assert.equal(f.doc.Tables.Count, 1);
  });
}

test('middle-of-cell insertion preserves subsequent existing paragraph and formatting', () => {
  const f = fixture({ middle: true });
  const result = generateDocxFromJSON({ paragraphs: blocks }, f.doc, f.anchor.ParaID);
  assert.equal(result.success, true, result.error);
  assert.deepEqual(f.paragraphs.filter(p => p.cell === f.a).map(p => p.text),
    ['anchor\r', 'Heading\r', 'First sentence\r', '\r', 'existing\r\u0007']);
  assert.equal(f.existing.Style, 'original');
  assert.equal(f.existing.Format.FirstLineIndent, 12);
});

test('WPS inserts a picture without an explicit type inline in an existing cell', () => {
  const f = fixture();
  const picture = { Width: 200, Height: 100 };
  f.doc.InlineShapes = {
    AddPicture(path, link, embed, range) {
      assert.deepEqual([path, link, embed], ['/project/校徽.png', false, true]);
      range.Text = '\u0001';
      return picture;
    }
  };
  const run = { url: '/project/校徽.png', width: 36, altText: '校徽' };
  const result = generateDocxFromJSON({ paragraphs: [{ runs: [run] }] }, f.doc, f.anchor.ParaID);
  assert.equal(result.success, true, result.error);
  assert.deepEqual(picture, { Width: 36, Height: 18, AlternativeText: '校徽' });
  assert.equal(f.neighbor.text, 'neighbor\r\u0007');
});

test('a 38-paragraph report and a subsequent append remain in the last cell', () => {
  const f = fixture({ compact: true });
  const report = Array.from({ length: 38 }, (_, i) => ({
    pStyle: i === 0 ? title : body, runs: [{ text: `Report paragraph ${i + 1}` }]
  }));
  const first = generateDocxFromJSON({ paragraphs: report }, f.doc, f.neighbor.ParaID);
  assert.equal(first.success, true, first.error);
  const second = generateDocxFromJSON({
    paragraphs: [{ pStyle: body, runs: [{ text: 'Conclusion' }] }],
    insertScope: first.nextInsertScope
  }, f.doc, first.lastParagraph.paraID);
  assert.equal(second.success, true, second.error);
  const own = f.paragraphs.filter(p => p.cell === f.b);
  assert.equal(own.length, 40);
  assert.equal(own[1].Style, 'title');
  assert.equal(own.at(-2).text, 'Report paragraph 38\r');
  assert.equal(own.at(-1).text, 'Conclusion\r\u0007');
  assert.equal(second.lastParagraph.paraID, own.at(-1).ParaID);
  assert.equal(f.anchor.text, 'anchor\r\u0007');
  assert.equal(f.after.text, 'after\r');
});

test('explicit after_table inserts outside the table, while a body anchor before it stays outside', () => {
  for (const scope of ['after_table', 'after_paragraph']) {
    const f = fixture();
    const anchor = scope === 'after_table' ? f.anchor : f.before;
    const r = generateDocxFromJSON({ paragraphs: [blocks[0]], insertScope: scope }, f.doc, anchor.ParaID);
    assert.equal(r.success, true, r.error);
    assert.deepEqual(f.paragraphs.filter(p => p.cell).map(p => p.text), ['anchor\r\u0007', 'neighbor\r\u0007']);
    assert.deepEqual(f.paragraphs.filter(p => !p.cell).map(p => p.text),
      ['before\r', 'Heading\r', 'after\r']);
    assert.equal(f.paragraphs.find(p => p.text === 'Heading\r').Range.Start < f.a.Range.Start, scope === 'after_paragraph');
  }
});

test('unsafe cell content is rejected before any write', () => {
  for (const data of [
    { paragraphs: [{ runs: [{ text: 'a\rb' }] }] },
    { paragraphs: [{ runs: [{ text: '\u0007' }] }] },
    { paragraphs: [{ tables: [{ rows: 1, columns: 1, cells: [[{ paragraphs: [] }]] }] }] },
    { paragraphs: blocks, insertScope: 'invalid' }
  ]) {
    const f = fixture();
    const r = generateDocxFromJSON(data, f.doc, f.anchor.ParaID);
    assert.ok(r.error);
    assert.equal(f.writes, 0);
  }
});
