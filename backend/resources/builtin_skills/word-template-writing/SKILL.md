---
name: word-template-writing
description: Write in Word or WPS from a user-saved template, imitate a reference, or apply its formatting to a specified document in editor chat.
---

# Locate the reference

For a saved template, use `list_file(path="template")` in the project, or list the specific project folder the user supplied. Gallery folders have stable IDs. Match the requested display name or original filename by reading candidate `metadata.json` files with `read_file`. If multiple templates match, use the supplied folder or ask which one to use. For a user-organized folder, list its files to find the writing guide.

Read the selected folder's current `instructions.md` (or the Markdown guide the user identified) with `read_file` before drafting. User edits in the gallery take effect here. Use `read_file` on relevant ranges of `document.json` for style definitions, sample blocks, table structure and section layout. Locate fixed artwork in `assets/` with `list_file` and pass the actual project-relative image path to the document tool. For a directly referenced open document, inspect the requested ranges with `read_document(mode="full")` and, when needed, `read_section_layout`.

# Choose the destination

1. Call `list_document` to match a user-named destination to current open-document metadata and use its explicit `docId`, even if another document is active or blank. Read the target range to find the insertion or replacement point unless the target is confirmed empty. Follow the requested scope and preserve surrounding content. If the named document is missing, read-only, or ambiguous, resolve that with the user before writing.
2. When the user wants a new draft and leaves the destination open, reuse a writable blank document, preferring the active one. Check that a candidate is empty, including tables and pictures. Keep the reference available for reading. If there is no suitable blank, call `create_document()` and wait for confirmation. Use the returned document ID. If Word opens a separate window and reports that its task pane is required, tell the user where to continue.
3. A saved guide may describe opening a template copy. The user’s choice of destination takes precedence. Keep that destination ID for every document operation, including page breaks and verification. Paragraph IDs in a saved snapshot describe the reference. Obtain insertion anchors from the live destination.

# Write and verify in the editor

Use the user's topic and materials for the content, and the Markdown guide for structure, typography and fixed elements. Replace sample names, figures, research results and citations with supported material or marked placeholders.

- Use `generate_document` for new content, supplying styles, tables, and images from the reference as needed. Start an empty document at `insertParaID=0`. For later blocks use the confirmed `lastParagraph.paraID`. For edits to existing content, use `edit_document` and, for an explicitly requested replacement, the replacement anchor returned by `delete_document`.
- For native content already open in the editor, use `copy_document` with a verified source range and target anchor where the host supports the transfer. Use `adjust_document` for margins. Use `insert_break` with the target ID at required page or section boundaries and continue at `paragraphAfterBreak.paraID`.
- Inspect the destination with `read_section_layout` before changing headers, footers or numbering. Apply `set_section_layout` only if its reported destination is compatible with the user's request. In Microsoft Word, advanced layout edits may open a copy. For an explicitly named in-place target, resolve that limitation before making such an edit.
- Read back the affected ranges from the same document. Compare the title, section order, tables, fixed artwork and omitted placeholders against the guide. Use `view_document` for visual checks where pagination matters. Report the edited document and any unresolved requirements.
