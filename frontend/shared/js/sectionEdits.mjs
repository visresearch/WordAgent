// Validate cross-section constraints before a live editor receives its first mutation.
export function orderedSectionEdits(settings, count) {
  const edits = Array.isArray(settings) ? settings : [settings];
  if (!edits.length || edits.some(e => !Number.isInteger(e?.section) || e.section < 1 || e.section > count)) {
    throw new Error('找不到指定节。');
  }
  if (new Set(edits.map(e => e.section)).size !== edits.length) throw new Error('请合并同一节的设置。');
  const oddEven = edits.map(e => e.evenAndOddHeaders).filter(value => value != null);
  if (new Set(oddEven).size > 1) throw new Error('奇偶页设置对整个文档生效。');
  return [...edits].sort((a, b) => a.section - b.section);
}
