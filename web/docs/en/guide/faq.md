# FAQ

## Unable to Fetch the Model List

- Check that your API key and Base URL are accurate—Base URL must be the API endpoint rather than the provider's homepage.
- For the official DeepSeek API, select **OpenAI compatible** and set Base URL to `https://api.deepseek.com`.
- Verify that your provider account is active and has remaining quota.
- If you are behind a proxy, verify the address and port under **Settings → General → Network proxy**.

See [Models & LLM Parameters](./api-config) for full instructions.

## The Agent Did Not Modify the Document

- Make sure you are in **Agent** mode; **Ask** mode never edits documents.
- Confirm that the selected model supports **Tool Calling** (GPT series or Qwen series models are recommended; DeepSeek V4 Pro also works as documented).
- Check the WordAgent desktop app console log for API or tool-call errors.
- If pending tracked changes are displayed, click the green **Accept** button to accept AI revisions or the red **Reject** button to revert them.

## Where Did the Temperature & Thinking Toggles Go?

Temperature moved from Personalization to **Settings → Models → gear icon next to an added model**, where it is saved per model alongside Top-p, Max Tokens, and Reasoning Effort. Click **Confirm → Save settings** after editing.

The legacy "Enable thinking" toggle in the chat input bar has been removed. Reasoning is now controlled via **Reasoning Effort** (default `medium`; `none` requests disabling reasoning if supported by the model). See [Edit LLM Model Parameters](./api-config#llm-model-parameters).

## External Agent Cannot Call the Document MCP Server

- Open the **MCP Server** page in the WordAgent desktop app and click **Start**. Use `http://127.0.0.1:3880/mcp/` (or the exact address shown in the UI).
- Keep the WordAgent add-in task pane open in the target document—both a running MCP Server and an open task pane are required.
- When both WPS and Microsoft Word are connected simultaneously, specify `host: "wps"` or `host: "word"` in tool calls.
- In Microsoft Word, keep only the target document's task pane open and pass `docId: 0`.

See [External Agent Document MCP Server](./mcp-server) for Codex setup and tool references.

## Generation Stalls or Context Gets Too Long

- Click **Stop** to halt the active task, narrow your scope, or start a new chat.
- Break long writing jobs into sequential steps such as *outline → section drafting → final review*.
- Temporarily disable unused MCP servers and Skills to reduce context and tool overhead.

## Add-in Does Not Appear in Word

- Verify the WordAgent backend is still running.
- WPS users: re-run [Install WPS Word Add-in](./wps-plugin) and restart WPS Office.
- Microsoft Word users: verify the HTTPS service, trusted self-signed certificate, and `manifest.xml` are properly configured—see [Launch Microsoft Word Add-in](./msword-plugin).

## macOS Blocks Opening WenCe AI

macOS releases are distributed via GitHub Releases outside the App Store. Right-click **WenCe AI.app → Open** in Finder; if macOS still blocks launch, allow it under **System Settings → Privacy & Security**. Make sure you downloaded the Apple Silicon package (`wence_ai-macos-arm64.dmg` or `.app.zip`).

## Duplicate Skill Name Error on Upload

Uploading a Skill never overwrites an existing one with the same name. Back up anything you want to keep, delete the existing Skill, and upload again—or click the folder icon on the Skill card to edit its directory directly.

## Reporting Other Issues

Please open an issue on [GitHub Issues](https://github.com/visresearch/WordAgent/issues) including your OS, Office/WPS version, model name, reproduction steps, and sanitized logs.
