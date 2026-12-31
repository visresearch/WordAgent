import assert from "node:assert/strict";
import test from "node:test";
import { parseDocumentRange } from "../src/components/js/api.js";
import { parseDocxToJSON } from "../src/components/js/docxJsonConverter.js";
import { executeStyleQuery } from "../src/components/js/docxQuery.js";

const normal = { name: "Calibri", size: 11, color: "#000000", bold: false };
const emphasis = { ...normal, size: 13.5, color: "#195499", bold: true };
const filters = { bold: true, fontSize: 13.5, color: "#195499" };
const run = (text, font = normal) => ({ text, font });
const mixed = [run("普通"), run("重点", emphasis)];

function search(doc, filters, type = "run") {
  assert.ifError(doc.error);
  return executeStyleQuery(doc, { type, filters }).matches.map(m => m.text);
}

function mockWord(t, paragraphs, inTable = false) {
  const previous = globalThis.Word;
  t.after(() => { globalThis.Word = previous; });
  const calls = { searches: [], fallbacks: [], batches: [], raw: 0 };
  const collection = items => ({ items, load() {} });
  const raw = () => { calls.raw++; throw new Error("document markup must not be read"); };
  t.after(() => assert.equal(calls.raw, 0));
  let pending = 0;
  const items = paragraphs.map(({ runs, matches, splitRanges, fallback, unsupported }, index) => ({
    text: runs.map(r => r.text).join(""), style: "正文", alignment: "Left", tableNestingLevel: +inTable,
    load() {}, inlinePictures: collection([]), getOoxml: raw,
    getRange() {
      return {
        getBookmarks: () => ({ value: ["_" + (123456780 + index) + "_p"] }),
        parentContentControlOrNullObject: { isNullObject: true, load() {} },
        getOoxml: raw,
      };
    },
    search(pattern, options) {
      calls.searches.push({ index, pattern, options });
      if (unsupported) throw new Error("host cannot search");
      const result = collection(matches ?? runs.flatMap(r => Array.from(r.text, ch => run(ch, r.font))));
      result.load = options => { pending++; calls.searches.at(-1).load = options; };
      return result;
    },
    split(delimiters, trimDelimiters, trimSpacing) {
      if (!splitRanges || trimDelimiters || trimSpacing || !delimiters.includes(" ")) throw new Error("cannot split");
      return collection(splitRanges);
    },
    getTextRanges() {
      calls.fallbacks.push(index);
      return collection(fallback ?? []);
    },
  }));
  const cells = items.map((para, cellIndex) => ({
    cellIndex, rowIndex: 0, load() {}, body: { text: para.text, paragraphs: collection([para]), load() {} },
  }));
  const table = {
    load() {}, rowCount: 1, rows: collection([{ load() {}, cells: collection(cells), preferredHeight: 21 }]),
    getRange() { return { getOoxml: raw }; },
  };
  const body = { paragraphs: collection(items), tables: collection(inTable ? [table] : []) };
  globalThis.Word = { run: fn => fn({ document: { body }, async sync() {
    if (pending) calls.batches.push(pending);
    pending = 0;
  } }) };
  return calls;
}

for (const [name, read] of [["indexed", () => parseDocumentRange()], ["body", () => parseDocxToJSON("body")]]) {
  test(name + " reads effective Word fonts, merging only adjacent characters with identical formatting", async t => {
    const calls = mockWord(t, [{ runs: [...mixed, run("覆盖", { ...emphasis, bold: false })] }]);
    const doc = await read();
    assert.deepEqual(search(doc, filters), ["重点"]);
    assert.deepEqual(search(doc, { fontSize: 11, bold: false }), ["普通"]);
    assert.deepEqual(search(doc, { ...filters, bold: false }), ["覆盖"]);
    const [query] = calls.searches;
    assert.equal(query.pattern, "?");
    assert.equal(query.options.matchWildcards, true);
    assert.ok(query.load.text && query.load.font.bold && query.load.font.size && query.load.font.color);
    assert.ok(!query.load.font.underlineColor);
    assert.deepEqual(calls.fallbacks, []);
  });

  test(name + " reads identical table cell text with different formatting in one batch", async t => {
    const calls = mockWord(t, [{ runs: mixed }, { runs: [run("普通重点")] }], true);
    const doc = await read();
    assert.deepEqual(search(doc, filters), ["重点"]);
    assert.deepEqual(search(doc, { ...filters, styleName: "正文", regex: "普通重点" }, "paragraph"), ["普通重点"]);
    assert.deepEqual(search(doc, { bold: false }), ["普通", "普通重点"]);
    const [table] = doc.paragraphs[0].tables;
    assert.deepEqual(table.rowHeights, [21]);
    assert.equal(table.rowHeightRules, undefined);
    assert.deepEqual(calls.batches, [2]);
    assert.deepEqual(calls.fallbacks, []);
  });
}

test("partial table reads search only the requested paragraph even with duplicate text", async t => {
  const calls = mockWord(t, [{ runs: [run("普通重点")] }, { runs: mixed }], true);
  const doc = await parseDocumentRange(0, -1, 0, 123456781, 123456781);
  assert.deepEqual(search(doc, filters), ["重点"]);
  assert.equal(doc.paragraphs[0].paraID, "123456781");
  assert.deepEqual(calls.searches.map(query => query.index), [1]);
});

test("incomplete host ranges retain the editor text without inventing a style", async t => {
  const calls = mockWord(t, [
    { runs: mixed, matches: [run("错误")], fallback: mixed },
    { runs: [run("本格")], unsupported: true, fallback: [run("别格", emphasis)] },
    { runs: [run("甲\t乙"), run("重点", emphasis)] },
  ], true);
  const doc = await parseDocumentRange();
  assert.deepEqual(search(doc, filters), ["重点", "重点"]);
  assert.deepEqual(search(doc, { bold: false }), ["普通", "甲\t乙"]);
  assert.deepEqual(search(doc, { regex: "本格" }), ["本格"]);
  assert.deepEqual(search(doc, { fontSize: 12 }), []);
  assert.deepEqual(calls.fallbacks.sort(), [0, 1]);
});

test("reads bounded batches without host round trips per character", async t => {
  const calls = mockWord(t, Array.from({ length: 70 }, () => ({ runs: mixed })));
  assert.equal(search(await parseDocumentRange(), filters).length, 70);
  assert.deepEqual(calls.batches, [32, 32, 6]);
});

test("a wildcard search omitting spaces retries the native split and preserves each font", async t => {
  const runs = [run("A "), run("B", emphasis)];
  const calls = mockWord(t, [{ runs, matches: [run("A"), runs[1]], splitRanges: [run("A"), run(" "), runs[1]] }], true);
  const doc = await parseDocumentRange();
  assert.deepEqual(search(doc, filters), ["B"]);
  assert.deepEqual(search(doc, { bold: false }), ["A "]);
  assert.deepEqual(calls.fallbacks, []);
});

test("mixed or unknown font values cannot match assumed defaults", async t => {
  mockWord(t, [{ runs: [run("未知", { name: "Calibri", size: 0, bold: null, italic: null, color: null })] }]);
  const doc = await parseDocumentRange();
  assert.deepEqual(search(doc, { fontName: "Calibri" }), ["未知"]);
  for (const condition of [{ bold: false }, { italic: false }, { color: "#000000" }, { fontSize: 12 },
    { underline: false }, { strikethrough: false }, { superscript: false }, { subscript: false }]) {
    assert.deepEqual(search(doc, condition), []);
  }
});

test("Word distinguishes RGB highlights, mixed colors and no highlight", async t => {
  mockWord(t, [{ runs: [
    run("黄色", { ...normal, highlightColor: "#ffff00" }),
    run("混合", { ...normal, highlightColor: "" }),
    run("无", { ...normal, highlightColor: null }),
    run("自定义", { ...normal, highlightColor: "#112233" }),
  ] }]);
  const doc = await parseDocumentRange();
  assert.deepEqual(search(doc, { highlight: true }), ["黄色", "自定义"]);
  assert.deepEqual(search(doc, { highlight: 7 }), ["黄色"]);
  assert.deepEqual(search(doc, { highlight: false }), ["无"]);
});
