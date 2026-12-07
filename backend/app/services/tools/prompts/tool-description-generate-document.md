Insert formatted content using a raw `document: DocumentOutput` object, required `insertParaID`, and optional `docId` (default `0`).

- `insertScope="after_paragraph"` (default) inserts after the exact anchor paragraph. If it belongs to an existing table cell, insert into that same cell, including after its last paragraph. Each title, paragraph, blank line, image, or native formula follows the normal ordered paragraph structure and styles.
- `insertScope="after_table"` explicitly inserts outside the outermost table containing the anchor. Use only when the intended destination is after the table, not inside a cell. New table blocks are not supported within an existing cell; nested-table insertion is rejected without moving the target.
- Pass `document` as an object, not an escaped JSON string or an extra nested wrapper.
- `document.paragraphs` is the ordered paragraph/table-block stream; no top-level `document.tables` or synthetic placement indices.
- Text runs require `rStyle`. Define every referenced style in `document.styles`; paragraph/run/cell/table arrays require at least 9/11/4/1 primitive values respectively, with no `null`.
- In WPS Writer, insert each native equation as a separate run, for example `{"formula":"\\frac{a}{b}"}`. Use LaTeX without `$` delimiters and omit `text` and `url`. This also works in table-cell paragraphs.
- Images are inline URL runs, with no `text`; keep URLs unchanged and preserve aspect ratio.
- Success returns `lastParagraph` with its ID, index, and native page range when available. Use `lastParagraph.paraID` and the returned `nextInsertScope` for the next append.
