// Transfer an upload unchanged to its native editor. Templates have their own
// stored JSON and must never reach this path.
export async function fetchWordAttachment(base, path, isCurrent) {
  if (!/^uploads\/[a-f0-9]{32}_[^/\\:\0]+\.docx$/i.test(path)) throw new Error('无效的 Word 附件路径。');
  if (!isCurrent()) throw new Error('操作已停止。');
  const response = await fetch(base + '/api/chat/file?path=' + encodeURIComponent(path));
  if (!response.ok) throw new Error('无法获取 Word 附件。');
  const file = await response.blob();
  if (!file.size || file.size > 50 * 1024 * 1024) throw new Error('Word 附件为空或超过 50 MB。');
  if (!isCurrent()) throw new Error('操作已停止。');
  return file;
}
