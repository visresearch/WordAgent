# Usage Guide

This page covers the everyday WordAgent workflow. If this is your first time, complete [Installation](./installation) and [Models & LLM Parameters](./api-config) first.

## Selecting a Model

The model selector next to the chat input only lists models added and enabled under **Settings → Models**. We recommend **GPT series** models first, followed by **Qwen series** models; this guide uses DeepSeek V4 Pro as a concrete example. Your model must support Tool Calling to read and edit Word documents.

## Choosing an Agent Mode

| Mode | Capabilities | Best For |
|---|---|---|
| **Agent** | Single agent that reads, searches, and edits documents, and invokes Skills, project files, and MCP tools | Drafting, polishing, translating, complex editing |
| **Ask** | Read-only analysis without generating or deleting Word content | Document Q&A, summarizing, information lookup |

Use **Agent** for writing, rewriting, translation, and structural editing; use **Ask** when you only want answers without modifying the document.

## Writing Effective Prompts

Describe your goal, scope, and output expectations in the input box. To target specific passages, select the text in Word first and click to attach the selection.

| Scenario | Example Prompt |
|---|---|
| Draft a new article | `Write a 1,500-word analysis of AI industry trends with level-3 headings and a summary.` |
| Revise existing text | `Rewrite the three selected paragraphs in a formal project report tone while preserving all facts and figures.` |
| Document Q&A | `Summarize the core conclusions of this document and cite the supporting paragraphs for each.` |
| Research & write | `Use the configured search MCP to research recent policies and draft a sourced analysis.` |
| Use a Skill | `Using the internal-comms Skill, rewrite the current content as a weekly team update.` |

For complex tasks, state what must remain unchanged first, then specify expected structure, length, tone, and whether external sources are needed.

## Reviewing Document Revisions

When **Agent** mode edits a document, pending changes are displayed using native Track Changes along with review controls in the add-in:

- Click the green **Accept** button to accept the AI revisions in the current document and keep the changes.
- Click the red **Reject** button to reject the changes and restore the original content.

For example, when revising "Internship Objectives" into 5 bullet points, you can inspect every change directly in WPS native Track Changes and comment balloons.

![Document editing and native tracked changes demo](/generate_document_2x.gif)

For modifying text inside a single paragraph or table cell, `edit_document` updates the content in place while preserving paragraph properties and `paraID`.

![In-place paragraph and table editing demo](/edit_document_2x.gif)

## Main Controls

- **Send / Stop**: Start or abort the active task.
- **New Chat**: Start a fresh conversation context without deleting previous history.
- **Selection / Attachments**: Attach the current Word selection or local files to context.
- **Model Gear Icon**: Configure Temperature, Top-p, Max Tokens, and Reasoning Effort in **Settings → Models**.
- **Settings**: Manage interface language, models, personalization, MCP, Skills, plugins, and data.

## Built-in Agent Tools

| Tool | Purpose | Agent | Ask |
|---|---|:---:|:---:|
| `read_document` | Read Word document content | ✅ | ✅ |
| `search_document` | Locate paragraphs by text or formatting | ✅ | ✅ |
| `generate_document` | Generate and insert styled content | ✅ | ❌ |
| `edit_document` | Replace paragraph text in place | ✅ | ❌ |
| `delete_document` | Delete a contiguous `paraID` range and complete tables | ✅ | ❌ |
| `create_document` | Create and open a blank DOCX document | ✅ | ❌ |
| `insert_break` | Insert line, page, or next-page section breaks | ✅ | ❌ |
| `load_skill_context` | Load an enabled Skill | ✅ | ✅ |
| File tools | List, read, and edit task files | ✅ | ✅ |
| `python_repl` | Execute Python data-processing code | ✅ | ❌ |
| MCP tools | Call enabled external MCP servers | ✅ | Depends on config |

Tool availability may evolve across versions; you do not need to pick tools manually.

Currently only **Agent** and **Ask** modes are provided. For modifying a single existing paragraph, `edit_document` is preferred because it updates body text without removing the paragraph mark or `pStyle`. Use `generate_document` to insert new structured content and `delete_document` to remove paragraphs or tables.

## Recommended Settings

- Interface language supports Simplified Chinese, English, Indonesian, Japanese, Korean, and Vietnamese under **Settings → General**.
- [Model parameters](./api-config#llm-model-parameters) are saved per model: default Temperature `0.5` (`0–2`), Top-p `1`, Max Tokens `8192`, and Reasoning Effort `medium`.
- Reasoning intensity is controlled in model parameters; the old "Enable thinking" toggle has been removed from the chat bar.
- Disable unused MCP servers and Skills to prevent accidental tool calls.
- [Long-term memory](./personalization#long-term-memory) is managed under **Settings → Personalization**; toggling the switch requires clicking **Save settings** at the bottom, while edited memory entries are saved separately via **Save memory**.
- To extract text from images, install the OCR plugin under **Settings → Plugins**; see [Plugin Management](./plugins) for custom plugins, removal, and installation logs.

If you encounter issues, see the [FAQ](./faq).

## Operating Documents via External Agents

You can also let external agents such as Codex read, search, and edit your active document through WordAgent's [Document MCP Server](./mcp-server). Start the service from the desktop app and keep the target document's add-in task pane open; external agents use their own model configurations.
