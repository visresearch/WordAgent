import { fetchWordAttachment } from '../../../../shared/js/wordAttachment.mjs';
import { encodeOfficeDocument } from './documentFiles.js';
import api from './api.js';

export async function readWordAttachment(request, isCurrent) {
  if (!globalThis.Office?.context?.requirements?.isSetSupported('WordApiHiddenDocument', '1.3')) {
    throw new Error('此 Word 版本不支持后台读取附件，请在 Word 打开文档后使用 read_document。');
  }
  const file = await fetchWordAttachment(api.getConfig().baseURL, request.path, isCurrent);
  const base64 = await encodeOfficeDocument(file);
  return globalThis.Word.run(async context => {
    if (!isCurrent()) throw new Error('操作已停止。');
    const hidden = context.application.createDocument(base64);
    const paragraphs = hidden.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    return { attachmentText: paragraphs.items.map(para => para.text).join('\n') };
  });
}
