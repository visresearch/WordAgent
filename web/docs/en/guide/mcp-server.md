# External Agent Document MCP Server

WordAgent exposes a **Document MCP Server** so external MCP-capable agents such as **Codex** can call WPS / Microsoft Word document tools directly. The external agent plans tasks and chooses tools, while WordAgent executes reads and edits live through the open add-in task pane.

| Usage | Configuration Entry | Call Direction |
|---|---|---|
| [Third-Party MCP Servers](./mcp) | Add-in **Settings → MCP** | WordAgent's built-in agent calls external tools (search, charts, etc.) |
| Document MCP Server | Desktop App **MCP Server** | External agents such as Codex call WordAgent's document tools |

## Starting the Service

1. Launch the WordAgent desktop app and keep the backend running.
2. Open the target WPS / Microsoft Word document and open the WordAgent add-in task pane.
3. Navigate to the **MCP Server** page in the desktop app, click **Start**, and confirm the status shows **Running**.
4. Add the displayed endpoint URL to your external client using **Streamable HTTP** transport.

![WordAgent Document MCP Server interface](/mcp-server.png)

Default endpoint URL:

```text
http://127.0.0.1:3880/mcp/
```

If you changed the backend host or port, use the exact URL shown in the desktop app. The external client must be able to reach your local WordAgent service.

Click **Stop** to disable the Document MCP endpoint, and **Start** to re-enable it. Keep the backend, office app, and target document's add-in task pane open during all calls.

## Configuring Codex

Register the server from a terminal with Codex CLI installed:

```bash
codex mcp add wordagent --url http://127.0.0.1:3880/mcp/
codex mcp list
```

Alternatively, add the following to `~/.codex/config.toml` (`%USERPROFILE%\.codex\config.toml` on Windows):

```toml
[mcp_servers.wordagent]
url = "http://127.0.0.1:3880/mcp/"
```

Codex CLI and IDE extensions share this MCP configuration. After saving, start a new session (or restart the IDE extension as prompted) and check enabled servers via `/mcp` in Codex CLI. See the [official OpenAI MCP documentation](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) for more details.

Once connected, you can prompt Codex with something like:

```text
Use the wordagent MCP to read the current Word document and revise "Internship Objectives" into 5 bullet points while preserving the original heading and paragraph styles. Read or search first to obtain paragraph IDs, then re-read after editing to confirm the result.
```

## Configuring Other Clients

For clients using the standard `mcpServers` JSON format, use the snippet shown in the desktop app:

```json
{
  "mcpServers": {
    "wordagent": {
      "url": "http://127.0.0.1:3880/mcp/"
    }
  }
}
```

If your client requires specifying a transport explicitly, select **Streamable HTTP** with the same `/mcp/` endpoint.

## Available Document Tools

| Tool | Description |
|---|---|
| `read_document` | Read paragraphs by index or `paraID`, supporting `full` and `lightweight` modes |
| `search_document` | Search the document by text regex or style filters to locate target paragraphs |
| `edit_document` | Replace a paragraph's body runs in place while preserving its paragraph style |
| `delete_document` | Delete a contiguous range by start/end `paraID`, including complete tables |
| `generate_document` | Insert styled structured content after `insertParaID` (`0` inserts at document start) |
| `insert_break` | Insert a line break, page break, or next-page section break after a paragraph |
| `adjust_document` | Update page margins (in cm) across all sections; omit sides to keep existing values |
| `create_document` | Create and open a new blank DOCX document |

### Targeting WPS vs. Microsoft Word

Use `host: "wps"` for WPS Office and `host: "word"` for Microsoft Word. You may omit `host` only when a single host is connected; when both are connected, `host` is required.

Example call to read a Microsoft Word document:

```json
{
  "host": "word",
  "docId": 0,
  "mode": "full"
}
```

In Microsoft Word, `docId` must be `0` (referring to the document owning the connected task pane). Keep only the target document's task pane open—if multiple Word panes are connected, the server will ask you to close extras. In WPS, `docId: 0` targets the active document, while nonzero values select another open document.

`read_document` returns top, bottom, left, and right margins in centimeters under `documentJson.meta.pageMarginsCm` (a side is `null` if sections differ). For example, to apply uniform page margins across all sections of the active WPS document:

```json
{"host":"wps","docId":0,"pageMarginsCm":{"top":2.5,"bottom":2.5,"left":3,"right":2}}
```

Omitting any side in `adjust_document` preserves its existing per-section values. Microsoft Word requires `WordApiDesktop 1.3` for reading and adjusting page margins.

### Editing Workflow & Styles

Always call `read_document` or `search_document` before editing to get current `paraID`s, and re-read after making changes. When passing `rStyle` IDs in `edit_document`'s `runs`, include the `styles` dictionary returned by a full read; omit `rStyle` to retain existing character formatting.

In Microsoft Word, `create_document` opens a new document. Close the old task pane and open the add-in inside the new document before issuing subsequent calls.

Write tools invoked by external agents execute directly in the add-in without entering the built-in chat's accept/reject queue. External clients manage their own models, reasoning settings, and tool policies; WordAgent's [Edit LLM Model Parameters](./api-config#llm-model-parameters) only govern built-in Agent / Ask chats.

## Monitoring Service Status

The desktop app displays the service state and **Recently Active Clients**. Clients remain listed for about 2 minutes after making an MCP request (indicating recent activity rather than a live open connection).

If a tool reports that the add-in page is disconnected, open the WordAgent task pane in your target document. If requests return HTTP 503, verify that **Start** has been clicked on the **MCP Server** page and that the backend is running.

Tables are always deleted via `delete_document`, e.g., `{"host":"wps","docId":0,"startParaID":145448706,"endParaID":130618599}`. Both IDs must come from the current document read and represent first/last endpoints in document order (not numeric bounds); omit `endParaID` to delete a single paragraph. To remove an entire table, pass the table object's `paraID` and `endParaID`. Partial-table ranges are rejected without modifying the document. The legacy `paraIDs` list parameter has been removed.
