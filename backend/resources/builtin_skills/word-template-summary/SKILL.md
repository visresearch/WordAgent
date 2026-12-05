---
name: word-template-summary
description: Extract a reusable Word template from an open document and save it to the gallery. Use when the user wants to capture its structure, formatting, images, and writing instructions for future documents.
---

# Save a Word template

1. Resolve the source `docId` from open-document metadata. Honor the document the user named. Use the active document when the request refers to it. A requested chapter or page range limits the writing guidance. The archive still contains the entire source document.
2. Read the outline with `read_document`. Inspect representative blocks in `full` mode for each distinct part, including the cover, headings, body, tables, figures, and appendices where present. Use `view_document` when the order, placement, or page break is unclear from the parsed content.
3. Use `read_section_layout` to map the cover, front matter, and body to their sections. Record which headers and footers appear on default, first, and even pages, which inherit from a previous section, the page-number format and start, and any page-count fields. Identify running titles that must change with the topic.
4. Write the gallery's Markdown instructions in the user's requested language, defaulting to the language of their request. Give the writer concrete anchors it can find in the parsed JSON, such as a heading, table label, or figure caption. Describe the section order, paragraph and character styles, table layout, and how figures relate to the text. Identify fixed assets such as a school emblem, and explain which illustrations, identities, findings, and citations need new material.
5. Call `save_document_template(docId, name, instructions)`. It archives the original file, the full parsed `document.json`, editable `instructions.md`, and extracted images under `assets/`. Confirm success from the tool result before directing the user to the gallery to review the template and edit its instructions.
