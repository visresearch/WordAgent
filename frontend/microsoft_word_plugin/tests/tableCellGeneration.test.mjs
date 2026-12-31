import assert from "node:assert/strict";
import test from "node:test";
import { generateDocxFromJSON } from "../src/components/js/docxJsonConverter.js";

function fixture(t, { middle = false, misplaced = false } = {}) {
  const previousWord = globalThis.Word;
  t.after(() => { globalThis.Word = previousWord; });
  const items = [];
  const nullObject = { isNullObject: true, load() {} };
  let nextId = 111111110;
  let cellAppends = 0;
  const collection = (cell) => ({
    get items() { return items.filter(p => p.cell === cell); },
    load() {}
  });
  const table = {
    parentTableOrNullObject: nullObject,
    getRange() {
      return { paragraphs: { items: items.filter(p => p.cell), load() {} } };
    },
    insertParagraph(value, location) {
      assert.equal(location, "After");
      const p = paragraph(value, null, false);
      const last = items.findLastIndex(p => p.cell);
      // Word may move the next paragraph's zero-width ID to the insertion point.
      p.bookmarks.push(...items[last + 1].bookmarks.splice(0));
      items.splice(last + 1, 0, p);
      return p;
    }
  };
  function createCell() {
    const cell = { isNullObject: false, load() {}, parentTable: table };
    cell.body = {
      paragraphs: collection(cell),
      getRange(location) {
        assert.equal(location, "Whole");
        return { cell };
      },
      insertParagraph(value, location) {
        assert.equal(location, "End");
        cellAppends++;
        const p = paragraph(value, misplaced ? null : cell, false);
        const index = items.findLastIndex(p => p.cell === cell);
        items.splice(index + 1, 0, p);
        // Some desktop Word builds return the old last paragraph here.
        return misplaced ? p : items[index];
      }
    };
    return cell;
  }
  const a = createCell(), b = createCell();
  function paragraph(text, cell, original = true) {
    const p = {
      text, cell, style: "original", font: {}, firstLineIndent: 12,
      bookmarks: original ? [`_${++nextId}_p`] : [],
      parentTableCellOrNullObject: cell || nullObject,
      getRange(location) {
        return {
          parentContentControlOrNullObject: nullObject,
          getBookmarks: () => ({ value: p.bookmarks }),
          insertInlinePictureFromBase64(bytes) {
            return (p.picture = { bytes });
          },
          insertBookmark: name => {
            for (const item of items) item.bookmarks = item.bookmarks.filter(old => old !== name);
            p.bookmarks.push(name);
          },
          insertText(value, insertLocation) {
            assert.equal(location, p.cell ? "Content" : "End");
            assert.equal(insertLocation, "End");
            p.text += value;
            const range = { font: {} };
            (p.ranges ??= []).push(range);
            return range;
          },
          compareLocationWith(range) {
            assert.equal(location, "Whole");
            return { value: p.cell === range.cell ? "Inside" : "After" };
          }
        };
      },
      insertParagraph(value, location) {
        assert.equal(location, "After");
        const index = items.indexOf(p);
        // Model the host's ambiguous "After" at the last cell paragraph:
        // the caller must use cell.body.insertParagraph instead.
        const sameCell = items[index + 1]?.cell === p.cell ? p.cell : null;
        const inserted = paragraph(value, sameCell, false);
        items.splice(index + 1, 0, inserted);
        return inserted;
      },
      delete() { items.splice(items.indexOf(p), 1); },
      search() { return { items: [{ font: {} }], load() {} }; }
    };
    return p;
  }
  const before = paragraph("before", null);
  const anchor = paragraph("anchor", a);
  const existing = middle ? paragraph("existing", a) : null;
  const neighbor = paragraph("neighbor", b);
  const after = paragraph("after", null);
  items.push(before, anchor, ...(existing ? [existing] : []), neighbor, after);
  globalThis.Word = {
    InsertLocation: { after: "After", end: "End" },
    run: callback => callback({
      document: { body: { paragraphs: { items, load() {} } } },
      async sync() {}
    })
  };
  return { items, a, anchor, existing, neighbor, after, get cellAppends() { return cellAppends; } };
}

const title = ["center", 18, 0, 0, 0, 0, 0, "title", 0];
const body = ["left", 18, 0, 0, 24, 0, 0, "body", 0];
const paragraphs = [
  { pStyle: title, runs: [{ text: "Heading" }] },
  { pStyle: body, runs: [{ text: "First" }, { text: " sentence" }] },
  { pStyle: body, runs: [] }
];

for (const middle of [false, true]) {
  test(`Word generates styled independent paragraphs inside a cell (middle=${middle})`, async t => {
    const f = fixture(t, { middle });
    const result = await generateDocxFromJSON({ paragraphs }, "111111112");
    assert.equal(result.success, true, result.error);
    const own = f.items.filter(p => p.cell === f.a);
    assert.deepEqual(own.map(p => p.text), ["anchor", "Heading", "First sentence", "", ...(middle ? ["existing"] : [])]);
    assert.deepEqual(own.map(p => p.style), ["original", "title", "body", "body", ...(middle ? ["original"] : [])]);
    assert.equal(own[2].firstLineIndent, 24);
    assert.equal(f.cellAppends, middle ? 0 : 3);
    assert.equal(f.neighbor.text, "neighbor");
    assert.equal(f.after.text, "after");
    assert.equal(result.insertedParaIDs.length, 3);
    assert.equal(result.nextInsertScope, "after_paragraph");
  });
}

test("Word explicitly inserts outside the table with after_table", async t => {
  const f = fixture(t);
  const r = await generateDocxFromJSON({ paragraphs, insertScope: "after_table" }, "111111112");
  assert.equal(r.success, true, r.error);
  assert.deepEqual(f.items.map(p => p.text), ["before", "anchor", "neighbor", "Heading", "First sentence", "", "after"]);
  assert.equal(f.items.filter(p => p.cell).length, 2);
  assert.deepEqual(f.after.bookmarks, ["_111111114_p"]);
  assert.deepEqual(f.items.slice(3, 6).map(p => p.bookmarks), r.insertedParaIDs.map(id => [`_${id}_p`]));
});

test("a valid image is loaded once for repeated uses and retains size and alternative text", async t => {
  const f = fixture(t);
  const bytes = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l1cAAAAASUVORK5CYII=";
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(Buffer.from(bytes, "base64")));
  const run = { url: "https://localhost:3000/ok.png", width: 24, height: 24, altText: "测试图标" };
  const data = { paragraphs: [{ runs: [run] }, { runs: [{ ...run }] }] };
  const result = await generateDocxFromJSON(data, "111111112");
  assert.equal(result.success, true, result.error);
  assert.equal(fetch.mock.callCount(), 1);
  for (const p of f.items.slice(2, 4)) {
    assert.deepEqual(p.picture, { bytes, width: 24, height: 24, altTextDescription: "测试图标" });
  }
});

test("Word requests archived template images using their project-relative paths", async t => {
  const f = fixture(t);
  const oldWindow = globalThis.window;
  t.after(() => { globalThis.window = oldWindow; });
  globalThis.window = {};
  const base = "template/12345678-1234-1234-1234-123456789abc/assets/";
  const paths = [base + "1.png", base + "original/校徽.png"];
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response(Uint8Array.of(1, 2, 3)));
  for (const [index, path] of paths.entries()) {
    if (index === 1) window.__WENCE_TEMP_DIR__ = "D:\\custom\\project\\temp";
    const url = index === 0 ? path : "D:\\custom\\project\\" + path.replaceAll("/", "\\");
    const result = await generateDocxFromJSON({ paragraphs: [{ runs: [{ url }] }] }, "111111112");
    assert.equal(result.success, true, result.error);
    const request = new URL(fetch.mock.calls[index].arguments[0]);
    assert.equal(request.pathname, "/api/chat/file");
    assert.equal(request.searchParams.get("path"), path);
    assert.equal(f.items[2].picture.bytes, "AQID");
  }
});

test("Word refuses to write into a paragraph unexpectedly placed outside the cell", async t => {
  const f = fixture(t, { misplaced: true });
  const r = await generateDocxFromJSON({ paragraphs }, "111111112");
  assert.match(r.error, /目标单元格/);
  assert.deepEqual(f.items.map(p => p.text), ["before", "anchor", "neighbor", "after"]);
});

test("Word rejects raw paragraph separators and nested tables before insertion", async t => {
  const f = fixture(t);
  for (const data of [
    { paragraphs: [{ runs: [{ text: "a\rb" }] }] },
    { paragraphs: [{ tables: [{ rows: 1, columns: 1, cells: [[{ paragraphs: [] }]] }] }] },
    { paragraphs, insertScope: "invalid" }
  ]) {
    const r = await generateDocxFromJSON(data, "111111112");
    assert.ok(r.error);
    assert.deepEqual(f.items.map(p => p.text), ["before", "anchor", "neighbor", "after"]);
  }
});
