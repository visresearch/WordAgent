# Third-Party MCP Servers

MCP (Model Context Protocol) is an open protocol that lets you connect **external tools and data sources** to your AI assistant, dramatically expanding what the agent can do.

This page explains how to add third-party tools for WordAgent's built-in agent under **Settings → MCP** in the add-in. If you want external agents such as Codex to operate on WPS / Microsoft Word documents, see [External Agent Document MCP Server](./mcp-server) and start the service from the desktop app's **MCP Server** page.

## Built-in web search

The Windows, Linux and macOS packages include Node.js and `open-websearch`. In **Settings → MCP**, expand **open-websearch** and click **Test connection** to check the local stdio handshake and tool list. You can skip installing Node.js or running npx.

Web search is enabled by default in Agent and Ask modes. Queries and URLs go to the relevant search engines and websites using your saved proxy settings. A successful local test does not guarantee network access. To turn search off, disable the entry and save your settings.

## What Is MCP?

With MCP, the AI can invoke external tools such as:

- Querying databases or local files
- Calling third-party APIs (weather, stock quotes, web search, etc.)
- Running scripts or commands
- Connecting to internal company systems

WordAgent automatically discovers and invokes tools from configured MCP servers with no code changes required.

## Configuring Remote MCP Servers via ModelScope

The [ModelScope MCP Hub](https://www.modelscope.cn/mcp) hosts many ready-to-use remote MCP servers (primarily documented in Chinese; you can also connect any standard Streamable HTTP or local `stdio` MCP server from other providers).

Two especially useful examples are **Tavily Search** and **Chart Visualization MCP Server**.

### Tavily Search (`tavily-mcp`)

**Tavily Search** is a web-search and page-extraction MCP tool built for AI agents, greatly improving research and up-to-date fact gathering.

![ModelScope MCP Hub](/modelscope.png)

![Tavily MCP configuration](/modelscope_tavily.png)

Open the server page, configure your `TAVILY_API_KEY` in the right-hand **Service Configuration** panel, set Transport Type to `Streamable Http`, Authentication to `No Auth`, and Validity to `Long-term`, then reset/generate the service to obtain the MCP JSON configuration:

```json
{
  "mcpServers": {
    "tavily-mcp": {
      "type": "streamable_http",
      "url": "https://mcp.api-inference.modelscope.net/xxxxxxxxxxxxxx/mcp"
    }
  }
}
```

Paste the JSON into the **MCP** tab in WordAgent's Settings panel and save.

![WordAgent MCP settings](/mcp.png)

### Chart Visualization MCP Server (`mcp-server-chart`)

**Chart Visualization MCP Server** generates charts (line charts, bar charts, pie charts, etc.) and returns image URLs directly—ideal for data analysis and report writing workflows.

![Chart Visualization MCP Server](/mcp-server-chart.png)

Example output in WordAgent:

![MCP chart example](/mcp_example.png)

::: tip Tip
Disable MCP servers you are not actively using to avoid unintended tool calls and unnecessary token consumption.
:::

## Verifying the Connection

After saving, click **Test connection** to verify your MCP configuration. For remote servers, WordAgent performs a real MCP initialization handshake using the configured transport; a success banner confirms the handshake succeeded (an HTTP 200 from the local test endpoint only indicates the test result was returned). `Streamable HTTP` servers may legally return HTTP 405 on `GET` requests, so the test sends `POST` to initialize. For manually added local `stdio` configurations, the test checks whether the command is available.

## Recommended MCP Servers (Ongoing)

| MCP Server | Description | Link | Hosted | Local |
|---|---|---|:---:|:---:|
| `tavily-mcp` | Web search and page content extraction | https://www.modelscope.cn/mcp/servers/@tavily-ai/tavily-mcp | ✅ | ✅ |
| `mcp-server-chart` | Visualization chart generation | https://www.modelscope.cn/mcp/servers/antvis/mcp-server-chart | ✅ | ✅ |
| `amap-maps` | Amap (Gaode Maps) geospatial and weather tools | https://www.modelscope.cn/mcp/servers/@amap/amap-maps | ✅ | ✅ |
| `bailian-image-gen-edited` | Alibaba Cloud Bailian image generation and editing | https://www.modelscope.cn/mcp/servers/Thetail/bailian-image-gen-edited | ✅ | ✅ |
| `mcp-trends-hub` | Cross-platform trending topic analysis | https://www.modelscope.cn/mcp/servers/@baranwang/mcp-trends-hub | ✅ | ✅ |
| `MCP-AIFetcher` | Headless Playwright web scraper MCP server | https://www.modelscope.cn/mcp/servers/chevalblanc/MCP-AIFetcher | ✅ | ✅ |
| `fetch` | Standard MCP web-content fetch server | https://www.modelscope.cn/mcp/servers/@modelcontextprotocol/fetch | ✅ | ✅ |
| `drawio-mcp` | Draw.io diagram creation tool | https://github.com/jgraph/drawio-mcp | ❌ | ✅ |
| `excalidraw` | Excalidraw diagramming MCP server | https://github.com/excalidraw/excalidraw-mcp | ❌ | ✅ |
| `everything` | Reference MCP server exercising all protocol features | https://www.modelscope.cn/mcp/servers/@modelcontextprotocol/everything | ❌ | ✅ |
