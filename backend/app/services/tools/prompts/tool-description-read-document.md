Read a document range using the shared Document Addressing rules.

- Required: `docId`. Range: `startParaIndex` / `endParaIndex` or `startParaID` / `endParaID`.
- `mode="lightweight"`: text, paragraph indices and IDs, plus WPS native formulas as LaTeX.
- `mode="full"` (default): also styles, tables, images, and native page ranges when available.
- Use `list_document` to inspect current document metadata and page margins; use `adjust_document` to set margins.
- If the document ID comes from a previous user turn, refresh it with `list_document` before using it. A failed read returns an explicit error; resolve the current target or range before retrying.
- Returns an ordered `paragraphs` stream with inline `{ "tables": [...] }` blocks, not a separate top-level `tables` field. Preserve this order when copying content.
- WPS native equations are returned in order as `{"formula":"..."}` runs. A `formulaError` run marks an equation whose LaTeX could not be recovered. Use full mode for table structure around equations.

Table metadata: `rowHeights` is a flat list of heights in points from top to bottom; `rowHeightRules` is a parallel optional list (0=auto, 1=at least, 2=exact; defaults to at least for supplied heights). Read tables also include `paraID` / `endParaID` anchors and native `pageStart` / `pageEnd` when available.
