# Project Overview

**WordAgent (WenCe AI)** is an AI agent-powered writing assistance system. After installing the add-in in office software (such as WPS Office or Microsoft Word), users can interact with the AI agent in natural language for **writing suggestions**, **content generation**, **structure optimization**, and more.

::: info
If the WPS add-in freezes on recent Windows versions, go to **Settings → Switch Window Management Mode** in WPS and switch to Multi-Component Mode. See [issue #1](https://github.com/visresearch/WordAgent/issues/1) for details.
:::

> WordAgent (WenCe AI): strategy-driven writing, smarter expression

![WordAgent](/banner.png)

## Architecture Summary

The backend API is built with FastAPI and communicates with the frontend add-in over streaming connections so LLM output is displayed in real time. The frontend is built with Vue 3 and JavaScript, centered around a bidirectional **DocxJSON** converter that translates between formatted Word documents and structured JSON.

The backend orchestrates agents using LangChain and LangGraph, with OpenAI- and Anthropic-compatible interfaces for streaming and tool calling. The frontend add-in talks to the backend over WebSocket, while the PySide6 desktop app manages service startup, add-in installation, and logs.

To enable stable generation of **structured Word documents**, the project defines a JSON schema modeled after HTML/CSS:

- **paragraphs**: ordered array of paragraphs containing multiple run items
  - **pStyle**: paragraph style ID (e.g., Heading 1, Body)
  - **runs**: array of text runs (smallest unit)
    - **text**: text content
    - **rStyle**: character style ID (e.g., bold, red)
  - **paraIndex**: paragraph index for positioning
  - **paraID**: unique paragraph identifier for edits
- **styles**: deduplicated dictionary of paragraph and character style definitions

## Key Advantages

1. **Cross-platform support**: backend desktop app supports Windows, Linux, and macOS, with add-ins for both WPS Office and Microsoft Word.
2. **Native rich text**: understands Word document structure and generates content matching the document's styles.
3. **Autonomous agent workflow**: understands task goals and document context, autonomously calling suitable tools to complete writing and editing tasks.
4. **Open and flexible**: supports custom APIs and local services, compatible with mainstream LLM providers.

## Preview

| WPS Add-in UI | Backend Qt Desktop UI |
|:--:|:--:|
| ![WPS Add-in](/wps_addon.png) | ![Qt Desktop UI](/QtGUI.png) |

## Usage Examples

**Single Agent Mode**: Suppose the user enters *"Revise my internship objectives into 5 bullet points."* The agent follows a **locate → read → understand → edit** workflow: it calls `search_document` to locate the target paragraphs, calls `read_document` to inspect their contents, calls `delete_document` to remove the old paragraphs, and finally calls `generate_document` to insert the revised content. The WPS add-in renders changes using native Track Changes and revision balloons so you can easily accept or reject them.

![Document generation and native tracked changes demo](/generate_document_2x.gif)

For targeted edits inside a single paragraph, the `edit_document` tool replaces paragraph text in place by `paraID` while preserving paragraph properties and ID—ideal for updating table cells.

![In-place paragraph editing demo](/edit_document_2x.gif)

## Pluggable Extensions

WordAgent supports three types of pluggable extensions: **MCP Servers**, **Skills**, and **Python Plugins**.

1. **MCP Server example**: After configuring MCP servers, the agent can call third-party APIs as tools. For instance, with **Amap MCP** and **Chart Visualization MCP Server**, when asked *"Check Changsha's weather for the next five days, plot a temperature line chart, and write a weather report"*, the agent fetches weather data, generates a chart URL, and renders the image inside the add-in.

![MCP example](/mcp_example.png)

2. **Skill example**: Skills package reusable workflows and domain guidelines (prompt templates, tool orchestration, domain writing rules). Once enabled, the agent loads and applies the right skill on demand for more consistent results.

![Skill example](/skill-example.png)

3. **Python Plugin example**: Installing `wordagent-plugin-ocr` under **Settings → Plugins** adds OCR text extraction for text-only models. Each plugin runs in an isolated environment and supports installation, removal, and custom GitHub plugins. See [Plugin Management](./plugins).

## External Agent Integration

The desktop app includes an **MCP Server** page allowing external agents such as Codex to call WPS / Microsoft Word document tools via `http://127.0.0.1:3880/mcp/`. Simply keep the target document's add-in task pane open to read, search, edit, or generate document content.

![Document MCP Server for external agents](/mcp-server.png)

For setup steps, Codex configuration, and tool references, see [External Agent Document MCP Server](./mcp-server).

## Developer Quick Start

### Prerequisites

- Node.js v22.12.0
- wpsjs 2.2.3
- Python 3.11.14
- Windows 10/11, Ubuntu 22.04, or macOS 10.15+

### Build the Frontend Add-in

```bash
cd frontend/wps_word_plugin       # WPS Word add-in
cd frontend/microsoft_word_plugin # or Microsoft Word add-in
pnpm install
pnpm build
```

### Run the Backend Service

```bash
cd backend
uv run python main.py
```

## Supported Office Software

| Office Software | Supported Versions |
|---------|---------|
| WPS Office (Linux) | 12.1.2.24722 or later |
| WPS Office (Windows) | Below 12.1.0.28043 |
| WPS Office (macOS) | A build with [WPS add-in support](./wps-plugin) |
| Microsoft Word (Windows, Web) | LTSC 2024 or later, requiring WordApi 1.6 or later |

## Roadmap

- [x] Single Agent mode
- [x] Remote MCP server integration
- [x] Local MCP server and Skill integration
- [x] Document MCP Server for external agents targeting WPS / Microsoft Word
- [x] Per-model generation parameters and reasoning effort settings
- [x] Context compaction
- [x] Short-term and long-term memory
- [x] Complex rich-text editing for tables, illustrations, and equations
- [ ] LAN access and cloud deployment beyond localhost

## Tested LLM APIs

| Model | Status |
|------|------|
| Qwen 3.6 Plus | ✅ Stable |
| GLM-5.1 | ✅ Stable |
| GPT 5.4 | ✅ Stable |
| MiniMax M2.5 | ✅ Stable |
| DeepSeek V4 Pro | ✅ Stable |
| Claude Sonnet/Opus | ✅ Stable |
| MiMo-V2.5 | ✅ Stable |

> **GPT series** models are recommended first, followed by **Qwen series** models. See the [evaluation report](https://github.com/visresearch/WordAgent/blob/master/backend/evaluation/README.md) for details. This documentation uses DeepSeek V4 Pro to demonstrate [model configuration](./api-config).

Development of this project used free quotas from [Alibaba Cloud Bailian](https://bailian.console.aliyun.com/) and [OpenRouter](https://openrouter.ai/models?q=free).

## License

This project is licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
