import assert from 'node:assert/strict';
import test from 'node:test';

import { deduplicateStyles, parseCellParagraphs } from '../src/components/js/docxJsonConverter.js';
import { executeStyleQuery } from '../src/components/js/docxQuery.js';

function makeParagraph(paraID, text, alignment = 1) {
  return {
    ParaID: paraID,
    Range: { Text: text },
    Format: {
      Alignment: alignment,
      LineSpacing: 12,
      LeftIndent: 0,
      RightIndent: 0,
      FirstLineIndent: 0,
      SpaceBefore: 0,
      SpaceAfter: 0,
      LineSpacingRule: 0
    }
  };
}

test('空单元格保留带 paraID 的空段落', () => {
  const cellRange = {
    Paragraphs: {
      Count: 1,
      Item() {
        return makeParagraph(123456789, '\r\u0007');
      }
    }
  };

  const paragraphs = parseCellParagraphs(cellRange, null);

  assert.equal(paragraphs.length, 1);
  assert.deepEqual(paragraphs[0], {
    paraID: 123456789,
    pStyle: ['center', 12, 0, 0, 0, 0, 0, '', 0],
    runs: []
  });
});

test('WPS uses each cell character’s font and leaves unavailable properties unknown', () => {
  const normal = { Name: 'Calibri', Bold: 0, Size: 11, Color: 0 };
  const emphasis = { Name: 'Calibri', Bold: -1, Size: 13.5, Color: 0x995419, Underline: 1 };
  const unknown = { Name: 'Calibri', Bold: 9999999, Size: 0, Color: null };
  const cell = (id, fonts) => {
    const para = makeParagraph(id, '普通重点\r\u0007');
    para.Range.Characters = {
      Count: para.Range.Text.length,
      Item: i => ({ Start: i - 1, Text: para.Range.Text[i - 1], Font: fonts[i - 1] })
    };
    return { paragraphs: parseCellParagraphs({ Paragraphs: { Count: 1, Item: () => para } }, null) };
  };
  const cells = [[cell(101, [normal, normal, emphasis, emphasis]), cell(102, Array(4).fill(unknown))]];
  const { styles, tables } = deduplicateStyles({ tables: [{ cells }] });
  const search = filters => executeStyleQuery({ styles, paragraphs: [{ tables }] }, { filters }).matches
    .map(match => [match.paragraphId, match.text]);
  assert.deepEqual(search({ bold: true, fontSize: 13.5, color: '#195499', underline: true }), [[101, '重点']]);
  assert.deepEqual(search({ bold: false }), [[101, '普通']]);
  assert.deepEqual(search({ fontSize: 12 }), []);
  assert.deepEqual(search({ color: '#000000' }), [[101, '普通']]);
});
