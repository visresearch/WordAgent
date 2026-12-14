# Built-in web search

The desktop build ships a native Node.js executable, a bundled [open-websearch](https://github.com/Aas-ee/open-webSearch) server and third-party license notices. The add-ins use the same backend settings and MCP client. End users need no system Node.js, npm, npx or local HTTP server.

## Build on the target platform

Use the official standalone Node.js 22 distribution with its LICENSE file. From the repository root, run

```sh
cd backend/resources/builtin_mcp/open-websearch
npm ci --ignore-scripts --no-audit --no-fund
npm run build
```

The build copies the Node executable for the current OS and architecture and bundles `stdio.mjs` and its locked dependencies into `dist/open-websearch.mjs`. The entry point registers the upstream tools directly with the MCP SDK to avoid CLI startup messages while preserving errors on stderr. PyInstaller collects only the Node executable, the script and the notices from `dist/`. Regenerate them after changing Node.js, the entry point, the lockfile or the build script.

## Runtime

- The backend resolves files from this directory's `dist/` in development and from `resources/builtin_mcp/open-websearch/` in the frozen app. It uses absolute paths and `MODE=stdio`. Searches use HTTP requests and the configured application proxy. The package does not include Playwright or a browser.
- Tool discovery runs locally. Each tool invocation starts its own stdio session. Only stateless definitions are cached. The settings connection test always performs fresh discovery.
- The built-in entry is on by default in packaged builds. The settings file stores an identifier and the enabled state. A plain same-name `npx -y open-websearch@latest` entry is recognized automatically. Pinned versions and custom same-name configurations retain priority.
- Run `python -m pytest -q tests/test_builtin_mcp.py` from `backend/`. Set `WENCE_TEST_PACKAGED_MCP=1` after PyInstaller to check the actual packaged files without a system Node executable on PATH.
