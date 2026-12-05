# Features & Controls

## Choosing an Agent Mode

WordAgent provides two agent modes:

| Mode | Description | Best For |
|---|---|---|
| **Agent Mode** | A single AI agent reads, searches, and directly edits your document | Drafting, rewriting, formatting, quick editing |
| **Ask Mode** | Read-only AI agent with document reading tools and no document write tools | Complex Q&A, document analysis, fact lookup |

Switch between **Agent** and **Ask** using the mode selector in the chat input area.

## Main Controls

- **Send**: submit your prompt and start the agent workflow.
- **Stop**: interrupt the current task if the agent is still generating or executing tools.
- **Settings**: open the Settings panel to configure models, personalization, MCP, Skills, plugins, and data.
- **Model Gear Icon**: edit Temperature, Top-p, Max Tokens, and Reasoning Effort for the active model on the Models page—see [Edit LLM Model Parameters](./api-config#llm-model-parameters).
- **Accept / Reject**: click the green button to accept AI revisions in the current document, or the red button to reject them.
- **New Chat**: start a fresh conversation context while preserving previous sessions.

Reasoning intensity is controlled by **Reasoning Effort** in model parameters; the old "Enable thinking" toggle has been removed from the chat bar. Use [Personalization](./personalization) to manage global prompts, quick templates, and long-term memory.

Under **Settings → Plugins**, you can install or remove isolated Python plugins such as OCR, or install custom plugins via GitHub URLs. See [Plugin Management](./plugins) for UI and setup instructions.

## Document & Agent Tools

The agent invokes tools automatically as needed. Tool availability by mode:

| Tool | Purpose | Agent | Ask |
|---|---|:---:|:---:|
| **`read_document`** | Read a specified range of the document | ✅ | ✅ |
| **`search_document`** | Locate paragraphs matching text or formatting criteria | ✅ | ✅ |
| **`generate_document`** | Generate styled content and insert it into Word | ✅ | ❌ |
| **`edit_document`** | Replace a single paragraph's body text by `paraID` while keeping its `pStyle` | ✅ | ❌ |
| **`delete_document`** | Delete a contiguous `paraID` range and complete tables | ✅ | ❌ |
| **`create_document`** | Create and open a new blank DOCX document | ✅ | ❌ |
| **`insert_break`** | Insert a line break, page break, or section break after a paragraph | ✅ | ❌ |
| **`mcp_tools`** | Invoke tools from enabled MCP servers | ✅ | Depends on config |
| **`load_skill_context`** | Load full instructions of an enabled Skill | ✅ | ✅ |
| **`list_file`** | List files in the task directory | ✅ | ✅ |
| **`read_file`** | Read task files | ✅ | ✅ |
| **`edit_file`** | Edit task files (does not modify the Word document body) | ✅ | ✅ |
| **`python_repl`** | Execute Python code | ✅ | ❌ |

::: info Note
All tools are invoked autonomously by the agent—you do not need to select or trigger them manually.
:::

::: warning Current Version Note
Only **Agent** and **Ask** modes are currently available. `edit_document` performs in-place single-paragraph edits in Agent mode; Ask mode never writes to or deletes Word content.
:::

## External Agent Document Tools

Click **Start** on the desktop app's **MCP Server** page to let external clients such as Codex invoke `read_document`, `search_document`, `edit_document`, `delete_document`, `generate_document`, `insert_break`, `adjust_document`, and `create_document` through the [Document MCP Server](./mcp-server). Keep the target document's add-in task pane open during calls.
