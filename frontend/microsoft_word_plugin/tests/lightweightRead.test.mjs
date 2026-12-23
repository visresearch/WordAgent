import assert from "node:assert/strict";
import test from "node:test";

import { parseDocxToJSONLightweight } from "../src/components/js/docxJsonConverter.js";
import { listDocuments, parseDocumentRange } from "../src/components/js/api.js";

function mockParagraph(text, bookmarkName) {
  const contentControl = { isNullObject: true, load() {} };
  return {
    text,
    getRange(name) {
      if (name === "Start") {
        return {
          getBookmarks() {
            return { value: [bookmarkName] };
          },
        };
      }
      if (name === "Whole") {
        return {
          parentContentControlOrNullObject: contentControl,
          getBookmarks() {
            return { value: [bookmarkName] };
          },
        };
      }
      throw new Error(`unexpected range: ${name}`);
    },
  };
}

test("full single-cell reads return the requested paragraph's text, stable ID and style", async t => {
  const items = ["站点", "35.7", "19.8"].map((text, i) => ({
    ...mockParagraph(text, "_" + (123456780 + i) + "_p"),
    load() {}, tableNestingLevel: 1, alignment: "Left",
    inlinePictures: { items: [], load() {} },
    getTextRanges() {
      const font = { name: "Calibri", size: 11, bold: true, color: "#195499", load() {} };
      return { items: [{ text, font, load() {} }], load() {} };
    },
  }));
  const body = { paragraphs: { items, load() {} }, tables: { items: [], load() {} } };
  const previous = globalThis.Word;
  t.after(() => { globalThis.Word = previous; });
  globalThis.Word = { run: fn => fn({ document: { body }, async sync() {} }) };
  const full = await parseDocumentRange(0, -1, 0, 123456781, 123456781);
  assert.equal(full.paragraphs.length, 1);
  const [p] = full.paragraphs;
  assert.deepEqual([p.paraID, p.paraIndex, p.inTable], ["123456781", 1, true]);
  assert.equal(p.runs[0].text, "35.7");
  assert.equal(full.styles[p.runs[0].rStyle][2], true);
  const pair = await parseDocumentRange(1, 2);
  assert.deepEqual(pair.paragraphs.map(item => item.runs[0].text), ["35.7", "19.8"]);
});

test("轻量读取仅返回段落文本、位置和 paraID", async t => {
  const items = [
    mockParagraph("第一段\r", "_123456789_p"),
    mockParagraph("\r", "_987654321_p"),
  ];
  const context = {
    document: {
      sections: {
        items: [{ pageSetup: { topMargin: 72, bottomMargin: 72, leftMargin: 85.05, rightMargin: 56.7, load() {} } }],
        load() {},
      },
      body: {
        text: "第一段",
        load() {},
        tables: { items: [], load() {} },
        inlinePictures: { items: [], load() {} },
        getRange() { return { pages: { load() {}, items: [1, 2, 3] } }; },
        paragraphs: {
          items,
          load() {},
        },
      },
    },
    async sync() {},
  };
  const previous = globalThis.Word;
  const previousOffice = globalThis.Office;
  globalThis.Office = { context: { document: { fileName: "report.docx", mode: "readOnly" }, requirements: { isSetSupported: () => true } } };
  globalThis.Word = {
    async run(callback) {
      return callback(context);
    },
  };
  t.after(() => { globalThis.Word = previous; globalThis.Office = previousOffice; });

  const result = await parseDocxToJSONLightweight(0, -1);

  assert.deepEqual(result, {
    paragraphs: [
      {
        runs: [{ text: "第一段", rStyle: "" }],
        paraIndex: 0,
        paraID: "123456789",
      },
      { runs: [], paraIndex: 1, paraID: "987654321" },
    ],
    _lightweight: true,
  });

  // 0,0 must remain a single-paragraph read, not an alias for the whole document.
  const first = await parseDocxToJSONLightweight(0, 0);
  assert.deepEqual(first.paragraphs, [result.paragraphs[0]]);

  const tail = await parseDocxToJSONLightweight(1, -1);
  assert.deepEqual(tail.paragraphs, [result.paragraphs[1]]);

  const read = await parseDocumentRange(0, -1, 0, null, null, "lightweight");
  assert.equal(Object.hasOwn(read, "meta"), false);
  assert.deepEqual(await listDocuments(), {
    count: 1, activeDocumentId: 0, documents: [{
      documentId: 0, documentName: "report.docx", totalParas: 2, pageCount: 3, isReadOnly: true,
      isEmpty: false, pageMarginsCm: { top: 2.54, bottom: 2.54, left: 3, right: 2 },
    }],
  });
});
