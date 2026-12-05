---
name: word-template-summary
description: Summarize a Word document (总结文档) into a reusable template and save it to the gallery. Use when the user wants to capture its structure, formatting, images, and writing instructions for future documents.
---

# Save a Word template

1. Call `list_document` to resolve the source `docId` from current open-document metadata. Honor the document the user named. Use the active document when the request refers to it. A requested chapter or page range limits the writing guidance. The archive still contains the entire source document.
2. Read the outline with `read_document` in this turn. Inspect representative blocks in `full` mode for each distinct part, including the cover, headings, body, tables, figures, and appendices where present. Use `view_document` when the order, placement, or page break is unclear from the parsed content.
3. Use `read_section_layout` to map the cover, front matter, and body to their sections. Record which headers and footers appear on default, first, and even pages, which inherit from a previous section, the page-number format and start, and any page-count fields. Identify running titles that must change with the topic.
4. Write the gallery's Markdown instructions in the user's requested language, defaulting to the language of their request. Give the writer concrete anchors it can find in the parsed JSON, such as a heading, table label, or figure caption. Describe the section order, paragraph and character styles, table layout, and how figures relate to the text. Identify fixed assets such as a school emblem, and explain which illustrations, identities, findings, and citations need new material.
5. Finish inspecting the selected source before archiving. If you inspected several documents together, read a representative range of the intended source separately with `read_document`. The archive tool takes its source identity from the editor's last confirmed read in this turn.
6. Call `summary_document(name, instructions)` once with the display name and the complete Markdown guide. The tool creates one folder under `template/` containing `metadata.json`, `instructions.md`, the original Word file, `document.json`, and an `assets/` directory. Native previews and embedded media are included when available. The archive and the gallery share these files. After success, report the name and the returned instructions path.
