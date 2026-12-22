function formatToolText(value) {
  if (value == null) return '';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

// A single model turn may start several calls to the same MCP tool.
// Unidentified events from older backends can only match other legacy events.
export function applyToolEvent(msg, event, t) {
  if (!msg.contentParts) msg.contentParts = [];
  const parts = msg.contentParts;
  const toolName = event.toolName || 'unknown_tool';
  const toolCallId = event.toolCallId ?? null;
  const isResult = event.type === 'mcp_tool_result';
  const argsText = formatToolText(event.args);
  const match = part => part.type === 'mcp' && part.toolName === toolName
    && (part.toolCallId ?? null) === toolCallId;

  for (let i = parts.length - 1; i >= 0; i--) {
    const part = parts[i];
    if (!match(part)) continue;
    if (part.completed) {
      if (toolCallId) return;
      continue;
    }
    if (isResult) {
      part.outputText = formatToolText(event.outputPreview) || t('chat.noOutput');
      part.completed = true;
      part.isError = !!event.isError;
      return;
    }
    if (toolCallId || (i === parts.length - 1 && part.argsText === argsText)) return;
    break;
  }

  parts.push({
    type: 'mcp',
    toolName,
    toolCallId,
    preview: t('chat.callMcp', { name: toolName }),
    argsText: isResult ? t('chat.unknownArguments') : argsText || t('chat.noArguments'),
    outputText: isResult ? formatToolText(event.outputPreview) || t('chat.noOutput') : t('chat.mcpWaiting'),
    completed: isResult,
    isError: !!event.isError
  });
}
