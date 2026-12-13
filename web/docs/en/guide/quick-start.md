# Quick Start

## 1. Download and Launch WordAgent (WenCe AI)

Download the packaged release for your platform from [GitHub Releases](https://github.com/visresearch/WordAgent/releases):

| Platform | Recommended Download |
|---|---|
| Windows 10/11 | `wence_ai-windows-x86_64-installer.exe` |
| Ubuntu / Debian | `wence_ai-linux-x86_64.deb` |
| macOS Apple Silicon | `wence_ai-macos-arm64.dmg` |

- WPS Office: Linux version 12.1.2.24722 or later; Windows version below 12.1.0.28043
- Microsoft Word (Windows, Web): LTSC 2024 or later (WordApi 1.6 or later)

Install and launch **WenCe AI / WordAgent**. For portable archives, Intel Mac, or running from source, see [Installation](./installation).

## 2. Load the Word Add-in

Follow the guide for your office suite:

- [Install WPS Word Add-in](./wps-plugin): for WPS Office on Windows, Linux, and macOS.
- [Launch Microsoft Word Add-in](./msword-plugin): for Windows, macOS, and Word for the web.

Once installed, WordAgent appears in the Word task pane sidebar.

## 3. Configure DeepSeek V4 Pro

1. Open **Settings → Models** in the add-in sidebar.
2. Add a `DeepSeek` provider, enter your official API key, set Base URL to `https://api.deepseek.com`, and select **OpenAI compatible** as the API type.
3. Fetch the model list, then add and enable **DeepSeek V4 Pro**.
4. Save settings and return to the chat view to select the model.

For full field details, see [Models & LLM Parameters](./api-config).

To adjust generation behavior, click the gear icon next to an added model to configure Temperature, Top-p, Max Tokens, and Reasoning Effort, then click **Confirm → Save settings**. By default, Max Tokens is `8192` and Reasoning Effort is `medium`.

## 4. Start Your First Task

Select **Agent** mode in the chat input bar and try:

```text
Read the current document, add a well-structured summary for the article, and keep the existing document style.
```

When edits are made to the document, the add-in displays pending changes using native Track Changes. Click the green **Accept** button to accept the AI revisions in the current document, or click the red **Reject** button to discard the changes and restore the original content.

## 5. Continue Configuring

- [How to Prompt](./how-to-ask)
- [Features & Agent Modes](./features)
- [Personalization](./personalization)
- [Third-Party MCP Servers](./mcp)
- [External Agent Document MCP Server](./mcp-server): let external clients such as Codex call document tools
- [Skills](./skills)
- [Plugin Management](./plugins): install OCR or custom Python plugins
