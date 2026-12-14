import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { createOpenWebSearchRuntime } from 'open-websearch/build/runtime/createRuntime.js';
import { setupTools } from 'open-websearch/build/tools/setupTools.js';
import manifest from 'open-websearch/package.json' with { type: 'json' };

// The upstream CLI always announces transport changes on stderr, even in quiet mode.
// Connect the tools directly so startup failures still reach the desktop console.
const server = new McpServer({ name: manifest.name, version: manifest.version });
setupTools(server, createOpenWebSearchRuntime());
await server.connect(new StdioServerTransport());
