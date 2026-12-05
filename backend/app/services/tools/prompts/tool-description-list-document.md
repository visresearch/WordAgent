List the documents currently accessible in the editor, reading fresh metadata at the time of the call. No arguments are needed.

- Returns `count`, `activeDocumentId`, and `documents` (active document first).
- Each item contains `documentId`, `documentName`, `totalParas`, `pageCount` when available, `isReadOnly`, `isEmpty`, and `pageMarginsCm`.
- Margins are in centimeters: `top`, `bottom`, `left`, `right`. A null side means section values differ; unavailable margin information may be null.
- Use the returned document IDs to address specific documents. Word task panes are bound to their own document (`documentId=0`); they cannot enumerate other Word windows.
- Call again after creating, switching, closing or modifying documents if current metadata is needed. This tool does not read body content.
- If the tool reports that the add-in is outdated, ask the user to reopen the updated add-in; do not retry until the client is updated.
