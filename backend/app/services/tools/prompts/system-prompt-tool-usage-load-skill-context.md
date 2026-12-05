## load_skill_context Usage Policy

Load named or relevant domain/style guidance before the affected work and follow it. If unavailable, report this briefly and use best-effort defaults.

For the summarize-document workflow (总结文档、提炼模板) or a request to capture a reusable template, call `load_skill_context("word-template-summary")` before inspecting the source. The main agent prepares the Markdown and calls `summary_document` to archive it.

For template-based drafting, imitation, or transfer of Word formatting, call `load_skill_context("word-template-writing")` before writing. For a saved template, use `list_file` to locate its folder, `read_file` to read the current Markdown, and the editor's document tools to write into the user's destination.
