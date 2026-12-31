Read a document range using the shared Document Addressing rules.

- Required: `docId`. Range: `startParaIndex` / `endParaIndex` or `startParaID` / `endParaID`.
- `mode="lightweight"`: text, paragraph indices and IDs, plus equation text from WPS.
- `mode="full"` (default): also styles, tables, images, and native page ranges when available.
- Use `list_document` to inspect current document metadata and page margins; use `adjust_document` to set margins.
- If the document ID comes from a previous user turn, refresh it with `list_document` before using it. A failed read returns an explicit error; resolve the current target or range before retrying.
- Returns an ordered `paragraphs` stream with inline `{ "tables": [...] }` blocks, not a separate top-level `tables` field. Preserve this order when copying content.
- WPS returns native equation text in `{"text":"...", "isFormula":true, "formulaFormat":"text"}` runs. Treat this as editor text and check the expression before writing it as LaTeX. A `formulaError` run indicates that the editor could not provide readable equation text. Use full mode for table structure around equations.

Table metadata: `rowHeights` is a flat list of heights in points from top to bottom; `rowHeightRules` is a parallel optional list (0=auto, 1=at least, 2=exact; defaults to at least for supplied heights). Read tables also include `paraID` / `endParaID` anchors and native `pageStart` / `pageEnd` when available.
