---
name: word-template-writing
description: Write a Word document from a saved gallery template or match formatting from an open Word reference. Use for template-based drafting, restyling existing content, and copying formatted ranges between supported documents.
---

# Write from a gallery template

In general chat, resolve the named entry with `list_document_templates`. Call `write_from_template` with its ID and the full writing request, including supplied facts, scope, language, and length. When the gallery has already supplied `writingRequest` and the selected template, begin with the steps below.

1. Read `writingRequest` and the latest user-saved Markdown in `instructions`. Use the supplied `snapshot` and `read_template_blocks` to locate headings, paragraph styles, tables, and captions in the archived JSON. Use `view_template_image` with an exact name from `images` when an image's identity determines whether it belongs in the output. If visual inspection is unavailable, use its caption and flag any unresolved identification.
2. Choose exemplars from `nativeLayout`. Fetch additional entries with `read_template_layout` as needed. For each output block, `source` is a zero-based **native layout** index. Optional `through` ends an inclusive native range. The parsed JSON has its own indices. Omit `texts` to copy the original content, including fixed artwork. To rewrite one block, supply one `texts` entry per paragraph, including paragraphs in table cells. A `null` entry retains the original paragraph. Reuse a paragraph exemplar for additional paragraphs in the same style.
3. Write in the requested language. Preserve required labels, spacing, and fixed graphics. Replace the reference author's details, topic-specific figures, captions, findings, and citations with material appropriate to the brief. Use placeholders for missing personal details. Match headings, numbering, and contents entries to the actual output.
4. Check `snapshot.sectionLayout` for inherited headers and footers, first-page and even-page variants, and numbering. Consecutive blocks from one native section form one output section. Use one-based **output** section numbers in `section_settings` to replace an old running title, restart numbering, or change a page variant. For alignment-only changes, omit the story's `text` to retain its fields and artwork. For rewritten stories, use `{TITLE}`, `{PAGE}`, `{NUMPAGES}`, and `{SECTIONPAGES}` for the title, current page, document total, and section total respectively.
5. For a long document, stage chapters with `draft_template_section` and give each a distinct name. Verify the title, chapter order, captions, and requested scope before calling `compose_template_document`. It emits named drafts in `section_names` order followed by `blocks`. Return the generated file link after successful composition.

# Match formatting in an open document

Use this workflow in editor chat for a direct transfer or edit. Identify the formatting reference, the content to keep or rewrite, and the destination from open-document metadata. Read the relevant ranges with `read_document` in `full` mode to locate source paragraph IDs and the target anchor.

- To copy existing content intact, call `copy_document` with `sourceDocID`, inclusive `start_paraID` and `end_paraID`, `targetDocID`, and `insertID`. Include whole tables. An anchor of 0 inserts at the start. WPS supports transfers between distinct open documents. In the Word add-in, both document IDs must be 0 and refer to the attached document.
- To restyle or rewrite content, use `edit_document` or `generate_document` with the reference's paragraph and run styles. Preserve table widths and merges, native pictures and their wrapping, and intentional page or section breaks. When replacing a deleted range, use the returned `replacementInsertParaID` for insertion. Read back a partial result before retrying.
- Read the destination with `read_section_layout` before applying requested header, footer, or numbering changes with `set_section_layout`. Report the returned destination if the editor creates a copy. Read back the affected range and use `view_document` when page layout matters.
