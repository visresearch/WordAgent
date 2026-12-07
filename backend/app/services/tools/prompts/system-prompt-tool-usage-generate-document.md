## generate_document Usage Policy

- Generate only new or changed content; do not reproduce unchanged regions or call for delete-only/analysis-only tasks.
- When asked to fill an existing table cell, use a paragraph anchor inside that cell with `insertScope="after_paragraph"`. Generate real separate paragraphs for headings and body text with their own styles; never concatenate an article into one run or one paragraph to fit a cell.
- To reformat an oversized paragraph already in a cell, preserve its text, use `edit_document` to make the anchor the first intended paragraph (or clear only that paragraph), then generate the remaining formatted paragraphs in the same cell. Do not delete a partially covered table.
- Use `insertScope="after_table"` only when the user wants content outside the containing table. Follow the returned `nextInsertScope` when appending a subsequent block.
- Split output only for payload size, independent validation, or page/section boundaries. Preserve order and keep tables with their neighboring content.
- In WPS, use `runs[].formula` for standalone or inline equations. Give the LaTeX source without delimiters. Use a separate paragraph (with its own `pStyle`) for a formula on its own line.

Table metadata: `rowHeights` is a flat list of heights in points from top to bottom; `rowHeightRules` is a parallel optional list (0=auto, 1=at least, 2=exact; defaults to at least for supplied heights). Read tables also include `paraID` / `endParaID` anchors and native `pageStart` / `pageEnd` when available.
