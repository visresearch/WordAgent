# System Architecture

## Overall Design

WordAgent uses FastAPI to power the backend API, and the WPS / Microsoft Word add-ins communicate with the backend over WebSocket to stream LLM output, tool call statuses, and errors in real time.

- **Frontend**: Built with Vue 3 and JavaScript, featuring a bidirectional DocxJSON converter that translates between formatted Word documents and JSON.
- **Backend**: Built with Python, LangChain, and LangGraph for agent orchestration, supporting OpenAI/Anthropic-compatible streaming and tool calling, bundled with a PySide6 desktop GUI.
- **External Agent Interface**: Exposes WPS / Microsoft Word document tools to clients such as Codex via a Streamable HTTP Document MCP Server, executing tool requests in the target document through the add-in's WebSocket bridge.

## Document Data Model

Stable generation of structured Word documents is at the core of WordAgent. The backend `DocumentOutput` schema separates content from styles: `paragraphs` holds the single ordered content stream, while `styles` holds deduplicated style arrays. Content nodes reference styles by IDs such as `pS_N`, `rS_N`, `cS_N`, and `tS_N`, much like HTML elements referencing CSS rules.

![DocxJSON Schema](/json_schema.png)

Every value in `styles` is an array of strings, numbers, or booleans—`null` is not allowed. Every style ID referenced by a content node must exist in `styles`.

| Style ID | Min Items | Array Order | Meaning |
|---|---|---|---|
| `pS_N` | 9 | `[alignment, lineSpacing, indentLeft, indentRight, indentFirstLine, spaceBefore, spaceAfter, styleName, lineSpacingRule]` | Paragraph alignment, line spacing, left/right/first-line indent, before/after spacing, style name, line spacing rule |
| `rS_N` | 11 | `[fontName, fontSize, bold, italic, underline, underlineColor, color, highlight, strikethrough, superscript, subscript]` | Font name, font size, bold, italic, underline, underline color, text color, highlight, strikethrough, superscript, subscript |
| `cS_N` | 4 | `[rowSpan, colSpan, alignment, verticalAlignment]` | Row span, column span, horizontal alignment, vertical alignment |
| `tS_N` | 1 | `[tableAlignment]` | Table alignment |

Paragraph alignment accepts `left`, `center`, `right`, or `justify`; colors use `#RRGGBB`. Common underline values are `0` (none), `1` (single), `3` (double), `4` (dashed), `6` (thick), and `11` (wave). Table alignment values are `0` (left), `1` (center), and `2` (right); row height rules are `0` (auto), `1` (at least), or `2` (exact).

## Agent Loop Architecture

Both **Agent** and **Ask** modes use a ReAct loop. **Agent** can read and modify documents; **Ask** is restricted to reading, searching, and analysis without generating or deleting Word content.

![Single Agent Loop Architecture](/single_agent_loop.png)

Available tools:

- **`read_document` / `search_document`**: Read document ranges and locate paragraphs by text or style.
- **`generate_document` / `edit_document` / `delete_document`**: Insert new styled content, edit a paragraph in place, or delete ranges (unavailable in Ask mode; `edit_document` preserves the paragraph's `pStyle`).
- **`create_document` / `insert_break`**: Create a blank document, or insert line breaks, page breaks, and section breaks.
- **`load_skill_context`**: Load enabled Skills on demand.
- **`list_file` / `read_file` / `edit_file`**: Work with task files in the project directory.
- **`python_repl`**: Run Python code for data processing (Agent mode).
- **MCP tools**: Invoke user-configured external services such as web search and chart generation.

Only **Agent** and **Ask** modes are currently provided. When rewriting a single existing paragraph, `edit_document(paraID, runs)` replaces its body text directly while preserving its paragraph style; Ask mode never writes to or deletes Word content.

## Model Parameters & Document MCP

Built-in Agent / Ask conversations load saved generation parameters per `(provider, model)` pair: **Temperature**, **Top-p**, **Max Tokens**, and **Reasoning Effort**. Parameters are stored in the local database; see [Edit LLM Model Parameters](./api-config#llm-model-parameters) for UI details.

WordAgent supports two MCP directions:

| Direction | Entry Point | Purpose |
|---|---|---|
| WordAgent → Third-Party MCP | Add-in **Settings → MCP** | Give the built-in agent external tools (search, charts, etc.) |
| External Agent → WordAgent Document MCP | Desktop App **MCP Server** | Let external clients like Codex invoke live WPS / Microsoft Word document tools |

The default external Document MCP endpoint is `http://127.0.0.1:3880/mcp/`. The target document's add-in sidebar must remain open during tool calls. External agents use their own model and reasoning configurations, whereas WordAgent's model parameters apply to built-in chats. See [External Agent Document MCP Server](./mcp-server).

## LangSmith Integration

WordAgent supports LangSmith tracing to inspect and analyze agent behavior, making debugging and prompt/tool tuning straightforward.

![LangSmith Tracing](/Langsmith.png)

## API Overview

![Frontend and Backend API Overview](/api.jpg)

Table row dimensions use parallel 1D arrays: `rowHeights: [25, 30]` specifies row heights from top to bottom in points, and `rowHeightRules: [1, 2]` specifies minimum or exact height (`0` = auto). On reads, `paraID` and `endParaID` anchor the first and last paragraphs of a table, and `pageStart` / `pageEnd` report native physical page numbers when available. Tables are always deleted via `delete_document(startParaID, endParaID)` spanning the full table rather than via separate table IDs or cell-by-cell clearing.
