import { strFromU8 } from 'fflate';
import { fetchWordAttachment } from '../../../../shared/js/wordAttachment.mjs';
import api from './api.js';
import { withTemporaryDocument } from './documentFiles.js';

export async function readWordAttachment(request, isCurrent) {
  const app = window.Application;
  const fs = app?.FileSystem;
  if (!app?.Documents?.Open || !app.Env?.GetTempPath || !fs?.writeAsBinaryString ||
      !(fs.unlinkSync || fs.Remove)) {
    throw new Error('此 WPS 版本不支持后台读取附件，请在 WPS 打开文档后使用 read_document。');
  }
  if (!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(request.requestId)) {
    throw new Error('无效的附件请求。');
  }
  const file = await fetchWordAttachment(api.getConfig().baseURL, request.path, isCurrent);
  const bytes = new Uint8Array(await file.arrayBuffer());
  const dir = app.Env.GetTempPath();
  if (!/^(?:[a-z]:[\\/]|\\\\|\/)/i.test(dir)) throw new Error('WPS 未提供本地临时目录。');
  const path = dir.replace(/[\\/]+$/, '') + '/wence-read-' + request.requestId + '.docx';
  if (!isCurrent()) throw new Error('操作已停止。');
  try {
    if (fs.writeAsBinaryString(path, strFromU8(bytes, true)) === false) throw new Error('无法创建附件临时副本。');
    return withTemporaryDocument(app, path, { readOnly: true }, temporary => {
      const text = temporary.Content?.Text;
      if (typeof text !== 'string') throw new Error('WPS 无法读取此附件。');
      return { attachmentText: text.replace(/\r\u0007/g, '\n').replace(/\r/g, '\n') };
    });
  } finally {
    if (fs.unlinkSync) fs.unlinkSync(path);
    else fs.Remove(path);
  }
}
