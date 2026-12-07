Render a document's page layout as PNG images at a fixed 120 DPI. Use this read-only tool to inspect pagination, headers, footers, or the placement of text, tables, and figures.

- `page_start` and `page_end` are inclusive physical page numbers starting at 1. Use the same number for both to view one page.
- View only 1 or 2 representative pages per call, including combine mode. Do not launch multiple view_document calls in parallel. Use read_document and read_section_layout for the remaining content and layout.
- `mode="single"` saves one PNG per page. `mode="combine"` stacks the pages vertically in page order into one PNG.
- `docId` selects the document. Omit it or pass 0 for the current document at render time. The result identifies the document actually rendered.
- The result lists the original 120 DPI PNG paths under `wence_data/project/temp/view_document/`. Models with vision receive compressed JPEG copies. If vision is unavailable, rely on parsed document/section evidence and disclose that visual inspection was unavailable.
