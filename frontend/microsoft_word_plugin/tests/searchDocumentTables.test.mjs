import assert from "node:assert/strict";
import test from "node:test";

import { executeQuery, executeStyleQuery, generateSummary } from "../src/components/js/docxQuery.js";

const tableDocument = {
  paragraphs: [
    { paraIndex: 0, paraID: 100, runs: [{ text: "Before table" }] },
    {
      tables: [
        {
          cells: [
            [
              {
                paragraphs: [
                  {
                    paraIndex: 1,
                    paraID: 101,
                    runs: [
                      { text: "Exact table ", rStyle: [] },
                      { text: "target", rStyle: [null, null, true] },
                    ],
                  },
                ],
              },
            ],
          ],
        },
      ],
    },
    { paraIndex: 2, paraID: 102, runs: [{ text: "After table" }] },
  ],
};

test("style query searches table cell paragraphs", () => {
  const result = executeStyleQuery(tableDocument, {
    type: "paragraph",
    filters: { regex: "Exact table target", regexFlags: "i" },
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].paragraphIndex, 1);
  assert.equal(result.matches[0].paragraphId, "101");
});

test("search resolves compressed styles for text and table cells without changing the cached document", () => {
  const document = {
    styles: {
      pS_1: ["left", 14, 0, 0, 0, 0, 0, "标题 1"],
      pS_2: ["center", 12, 0, 0, 0, 0, 0, "正文"],
      rS_1: ["Calibri", 13, true, false, 0, "#000000", "#195499"],
      rS_2: ["Calibri", 11, false, false, 0, "#000000", "#000000"],
    },
    paragraphs: [
      { paraID: "100", pStyle: "pS_1", runs: [{ text: "标题", rStyle: "rS_1" }] },
      { tables: [{ cells: [[{ paragraphs: [
        { paraID: "101", pStyle: "pS_2", runs: [{ text: "表值", rStyle: "rS_2" }] }
      ] }]] }] },
      { paraID: "102", pStyle: "pS_2", runs: [{ text: "正文", rStyle: "rS_2" }] },
    ],
  };
  const before = structuredClone(document);
  const ids = (type, filters) => executeStyleQuery(document, { type, filters }).matches.map(m => m.paragraphId);
  assert.deepEqual(ids("run", { bold: true }), ["100"]);
  assert.deepEqual(ids("run", { bold: false }), ["101", "102"]);
  assert.deepEqual(ids("run", { color: "#195499", fontSize: 13 }), ["100"]);
  assert.deepEqual(ids("paragraph", { styleName: "标题" }), ["100"]);
  assert.deepEqual(ids("paragraph", { alignment: "center", bold: false }), ["101", "102"]);
  assert.deepEqual(ids("paragraph", { regex: "表值" }), ["101"]);
  assert.deepEqual(executeQuery(document, { query: { term: { field: "isBold", value: true } } }).matchedIndices, [0]);
  assert.equal(generateSummary(document).headings.length, 1);
  assert.deepEqual(document, before);
});

test("text-only run query matches text split across runs", () => {
  const result = executeStyleQuery(tableDocument, {
    type: "run",
    filters: { regex: "Exact table target", regexFlags: "i" },
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].text, "Exact table target");
});

test("run style query searches table cell paragraphs", () => {
  const result = executeStyleQuery(tableDocument, {
    type: "run",
    filters: { bold: true },
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].text, "target");
  assert.equal(result.matches[0].paragraphIndex, 1);
});

test("a missing style reference cannot imply defaults or prevent text matches", () => {
  const doc = { paragraphs: [{ pStyle: "pS_unknown", runs: [{ text: "target", rStyle: "rS_unknown" }] }] };
  const count = (type, filters) => executeStyleQuery(doc, { type, filters }).matchCount;
  assert.equal(count("run", { bold: false }), 0);
  assert.equal(count("paragraph", { alignment: "left" }), 0);
  assert.equal(count("paragraph", { text: "target" }), 1);
});

test("paragraph search requires a single text run to satisfy all font filters", () => {
  const doc = {
    styles: {
      rS_1: ["Calibri", 12, true, false, 0, "#000000", "#000000"],
      rS_2: ["Calibri", 18, false, false, 0, "#000000", "#FF0000"],
    },
    paragraphs: [
      { runs: [{ text: "黑粗体", rStyle: "rS_1" }, { text: "红色常规", rStyle: "rS_2" }] },
      { runs: [{ url: "picture.png" }] },
    ],
  };
  const count = filters => executeStyleQuery(doc, { type: "paragraph", filters }).matchCount;
  assert.equal(count({ bold: true, fontSize: 18, color: "#FF0000" }), 0);
  assert.equal(count({ bold: false, fontSize: 12 }), 0);
  assert.equal(count({ regex: "粗体红色", bold: false, fontSize: { gt: 14 }, color: "#ff0000" }), 1);
  assert.equal(count({ bold: true, color: "#000000" }), 1);
});

test("query DSL searches table cell paragraphs", () => {
  const result = executeQuery(tableDocument, {
    query: { match: { field: "text", query: "Exact table target" } },
    context: 0,
  });

  assert.equal(result.found, true);
  assert.equal(result.matchedCount, 1);
  assert.equal(result.paragraphs[0].paraID, 101);
});

test("cell.text without cell paragraphs is not searchable", () => {
  const result = executeStyleQuery(
    { paragraphs: [{ tables: [{ cells: [[{ text: "obsolete text" }]] }] }] },
    { type: "run", filters: { regex: "obsolete text", regexFlags: "i" } }
  );

  assert.equal(result.matchCount, 0);
});

test("style query retains opaque Microsoft Word paragraph IDs", () => {
  const document = { paragraphs: [{ paraID: "  word:paragraph/1  ", runs: [{ text: "Target" }] }] };
  const result = executeStyleQuery(document, { type: "paragraph", filters: { text: "Target" } });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].paragraphId, "word:paragraph/1");
});
