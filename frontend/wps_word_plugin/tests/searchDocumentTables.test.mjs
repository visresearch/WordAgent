import assert from 'node:assert/strict';
import test from 'node:test';

import { executeQuery, executeStyleQuery } from '../src/components/js/docxQuery.js';

const tableDocument = {
  paragraphs: [
    { paraIndex: 0, paraID: 100, runs: [{ text: 'Before table' }] },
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
                      { text: 'Exact table ', rStyle: [] },
                      { text: 'target', rStyle: [null, null, true] }
                    ]
                  }
                ]
              }
            ]
          ]
        }
      ]
    },
    { paraIndex: 2, paraID: 102, runs: [{ text: 'After table' }] }
  ]
};

test('style query searches table cell paragraphs', () => {
  const result = executeStyleQuery(tableDocument, {
    type: 'paragraph',
    filters: { regex: 'Exact table target', regexFlags: 'i' }
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].paragraphIndex, 1);
  assert.equal(result.matches[0].paragraphId, 101);
});

test('text-only run query matches text split across runs', () => {
  const result = executeStyleQuery(tableDocument, {
    type: 'run',
    filters: { regex: 'Exact table target', regexFlags: 'i' }
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].text, 'Exact table target');
});

test('run style query searches table cell paragraphs', () => {
  const result = executeStyleQuery(tableDocument, {
    type: 'run',
    filters: { bold: true }
  });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].text, 'target');
  assert.equal(result.matches[0].paragraphIndex, 1);
});

test('combined paragraph filters must match the same WPS text or formula run', () => {
  const doc = {
    paragraphs: [{ paraID: 42, runs: [
      { text: 'Equation ', rStyle: ['Calibri', 12, true] },
      { formula: 'x^2', rStyle: ['Cambria Math', 18, false] }
    ] }]
  };
  const query = bold => executeStyleQuery(doc, {
    type: 'paragraph', filters: { bold, fontSize: 18, regex: 'Equation x' }
  });
  assert.equal(query(true).matchCount, 0);
  assert.equal(query(false).matches[0].paragraphId, 42);
});

test('query DSL searches table cell paragraphs', () => {
  const result = executeQuery(tableDocument, {
    query: { match: { field: 'text', query: 'Exact table target' } },
    context: 0
  });

  assert.equal(result.found, true);
  assert.equal(result.matchedCount, 1);
  assert.equal(result.paragraphs[0].paraID, 101);
});

test('cell.text without cell paragraphs is not searchable', () => {
  const result = executeStyleQuery(
    { paragraphs: [{ tables: [{ cells: [[{ text: 'obsolete text' }]] }] }] },
    { type: 'run', filters: { regex: 'obsolete text', regexFlags: 'i' } }
  );

  assert.equal(result.matchCount, 0);
});

test('formula runs are searchable as text and retain numeric WPS paragraph IDs', () => {
  const document = {
    paragraphs: [{
      paraID: 42,
      runs: [{ text: 'Equation ' }, { formula: 'x^2', rStyle: [null, null, true] }]
    }]
  };
  const result = executeStyleQuery(document, { type: 'run', filters: { text: 'x^2', bold: true } });

  assert.equal(result.matchCount, 1);
  assert.equal(result.matches[0].text, 'x^2');
  assert.equal(result.matches[0].paragraphId, 42);
  assert.equal(executeQuery(document, { query: { match: { query: 'Equation x^2' } } }).matchedCount, 1);
});
