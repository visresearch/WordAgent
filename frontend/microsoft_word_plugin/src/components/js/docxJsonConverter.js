/**
 * Microsoft Office Word 文档与 JSON 双向转换工具
 *
 * 基于 Office.js Word API 实现，功能对标 WPS 版本：
 * 1. parseDocxToJSON - 将 Word 文档内容解析为 JSON 格式
 * 2. generateDocxFromJSON - 从 JSON 数据生成 Word 文档
 *
 * 后端 DocumentOutput 数据结构（JSONC 精简示意）：
 * {
 *   paragraphs: [              // 唯一的有序内容流
 *     {                        // 普通段落
 *       pStyle: "pS_1",       // 必填：styles 中的段落样式 ID
 *       runs: [                // 空数组表示空白段落
 *         { text: "正文", rStyle: "rS_1" },
 *         {                    // 图片 run：省略 text
 *           url: "image.png",
 *           width: 320,
 *           height: 240,
 *           left: 0,
 *           top: 0,
 *           wrapType: "inline",
 *           altText: "图片说明"
 *         }
 *       ]
 *     },
 *     {                        // 表格块，位于相邻段落之间
 *       tables: [{
 *         rows: 1,
 *         columns: 1,
 *         cells: [[{
 *           text: "单元格",   // 简单模式
 *           rStyle: "rS_1",   // 简单模式下可选
 *           cStyle: "cS_1",   // 必填
 *           paragraphs: [{    // 可选：多段落模式；提供后忽略 text
 *             text: "单元格段落",
 *             pStyle: "pS_1",
 *             rStyle: "rS_1",
 *             runs: [{ text: "单元格段落", rStyle: "rS_1" }]
 *           }]
 *         }]],
 *         tStyle: "tS_1",
 *         columnWidths: [120],                 // 可选，单位：磅
 *         rowHeights: [40],                    // 可选，每行高度（磅）
 *         rowHeightRules: [1]                  // 可选：0=自动，1=最小，2=固定
 *       }]
 *     }
 *   ],
 *   styles: {                  // 所有引用 ID 都必须在这里定义
 *     pS_1: [alignment, lineSpacing, indentLeft, indentRight,
 *            indentFirstLine, spaceBefore, spaceAfter, styleName, lineSpacingRule],
 *     rS_1: [fontName, fontSize, bold, italic, underline, underlineColor,
 *            color, highlight, strikethrough, superscript, subscript],
 *     cS_1: [rowSpan, colSpan, alignment, verticalAlignment],
 *     tS_1: [tableAlignment]
 *   }
 * }
 *
 * read_document(full) 的读取结果是上述结构的扩展：普通段落还会带 paraID、
 * paraIndex，以及客户端支持时的 pageStart/pageEnd；顶层也可能带 hasTOC
 * 和 tocFieldCode。这些读取元数据不属于后端生成用的 DocumentOutput。
 *
 * 图片作为段落内 inline runs（无 text、有 url），与 WPS 版一致。
 * Office 解析时将 InlinePicture 上传到本地服务，保存到 project/temp，url 只记录文件路径；
 * 插入时用 insertInlinePictureFromBase64。本地/相对路径的解析规则与 WPS 相同（相对路径相对 wence_data/project）。
 */

/* global Office, Word */

import { officeOrigin } from "./officeOrigin.mjs";
import { parseParaIDFromContentControlMetadata } from "./contentControlMetadata.mjs";

// ============== 样式数组索引常量 ==============

const PSTYLE = {
  ALIGNMENT: 0,
  LINE_SPACING: 1,
  INDENT_LEFT: 2,
  INDENT_RIGHT: 3,
  INDENT_FIRST_LINE: 4,
  SPACE_BEFORE: 5,
  SPACE_AFTER: 6,
  STYLE_NAME: 7,
  LINE_SPACING_RULE: 8,
};

const RSTYLE = {
  FONT_NAME: 0,
  FONT_SIZE: 1,
  BOLD: 2,
  ITALIC: 3,
  UNDERLINE: 4,
  UNDERLINE_COLOR: 5,
  COLOR: 6,
  HIGHLIGHT: 7,
  STRIKETHROUGH: 8,
  SUPERSCRIPT: 9,
  SUBSCRIPT: 10,
};

const CSTYLE = {
  ROW_SPAN: 0,
  COL_SPAN: 1,
  ALIGNMENT: 2,
  VERTICAL_ALIGNMENT: 3,
};

// 默认样式值
const DEFAULT_PSTYLE = ["left", 0, 0, 0, 0, 0, 0, "", 0];
const DEFAULT_RSTYLE = ["", 12, false, false, 0, "#000000", "#000000", 0, false, false, false];
const DEFAULT_CSTYLE = [1, 1, "left", "center"];
const DEFAULT_IMAGE_PSTYLE = ["center", 0, 0, 0, 0, 0, 0, "", 0];
const DEFAULT_FALLBACK_FONT_NAME = "Calibri";
const PARA_ID_PATTERN = /^[+-]?(0|[1-9]\d*)$/;

const BASE_FONT_READ_PROPERTIES =
  "name,size,bold,italic,underline,color,highlightColor,strikeThrough,superscript,subscript";

function supportsRequirementSet(name, version) {
  try {
    return Boolean(
      typeof Office !== "undefined" &&
        Office.context?.requirements?.isSetSupported(name, version)
    );
  } catch (error) {
    return false;
  }
}

function getLoadedParagraphPageRange(pageCollection) {
  const pageIndexes = (pageCollection?.items || [])
    .map((page) => Number(page?.index))
    .filter((index) => Number.isInteger(index) && index >= 1);
  if (pageIndexes.length === 0) {
    return {};
  }
  return {
    pageStart: Math.min(...pageIndexes),
    pageEnd: Math.max(...pageIndexes),
  };
}

async function loadParagraphPageRanges(context, paragraphs, location = "Content") {
  const result = new Map();
  if (!supportsRequirementSet("WordApiDesktop", "1.2")) {
    return result;
  }

  try {
    const pending = [];
    for (const paragraph of paragraphs || []) {
      const pages = paragraph.getRange(location).pages;
      pages.load("items/index");
      pending.push({ paragraph, pages });
    }
    await context.sync();
    for (const { paragraph, pages } of pending) {
      const pageRange = getLoadedParagraphPageRange(pages);
      if (pageRange.pageStart && pageRange.pageEnd) {
        result.set(paragraph, pageRange);
      }
    }
  } catch (error) {
    console.warn(
      "[docxJsonConverter] 无法读取 Microsoft Word 物理页码:",
      error?.message || error
    );
  }
  return result;
}

async function getParagraphLocationByParaID(paraID) {
  const normalizedParaID = normalizeParaID(paraID);
  if (!normalizedParaID) {
    return null;
  }

  try {
    return await Word.run(async (context) => {
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load("items/uniqueLocalId");
      await context.sync();

      const paraIDs = await resolveParagraphParaIDs(context, paragraphs.items);
      const paraIndex = paraIDs.findIndex((id) => id === normalizedParaID);
      if (paraIndex < 0) {
        return null;
      }

      const paragraph = paragraphs.items[paraIndex];
      const pageRanges = await loadParagraphPageRanges(context, [paragraph]);
      return {
        paraID: Number(normalizedParaID),
        paraIndex,
        ...(pageRanges.get(paragraph) || {}),
      };
    });
  } catch (error) {
    console.warn(
      "[docxJsonConverter] 无法读取段落位置:",
      error?.message || error
    );
    return null;
  }
}

function getFontReadProperties(includeUnderlineColor) {
  return includeUnderlineColor
    ? BASE_FONT_READ_PROPERTIES.replace("underline,color", "underline,underlineColor,color")
    : BASE_FONT_READ_PROPERTIES;
}

function getLoadedUnderlineColor(font, includeUnderlineColor) {
  if (!includeUnderlineColor) {
    return "#000000";
  }
  try {
    return font.underlineColor || "#000000";
  } catch (error) {
    return "#000000";
  }
}

function normalizeParaIdValue(value) {
  if (value === null || value === undefined) {
    return null;
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? trimmed : null;
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return String(value);
  }
  return null;
}

function normalizeParaID(value) {
  const id = normalizeParaIdValue(value);
  return id && PARA_ID_PATTERN.test(id) ? String(Number(id)) : null;
}

function isDocumentStartInsertParaID(value) {
  return normalizeParaID(value) === "0";
}

function createSignedNineDigitParaID(existingIDs = new Set()) {
  for (let attempt = 0; attempt < 5000; attempt++) {
    const absValue = Math.floor(100000000 + Math.random() * 900000000);
    const id = `${absValue}`;
    if (!existingIDs.has(id)) {
      return id;
    }
  }
  throw new Error("生成唯一 9 位随机 paraID 失败");
}

function toHiddenBookmarkNameFromParaID(paraID) {
  const id = normalizeParaID(paraID);
  if (!id) {
    return null;
  }
  if (id.startsWith("-")) {
    return `_${id.slice(1)}_n`;
  }
  return `_${id}_p`;
}

function insertParagraphIDBookmark(paragraph, paraID) {
  const bookmarkName = toHiddenBookmarkNameFromParaID(paraID);
  if (!bookmarkName) {
    throw new Error(`invalid paraID bookmark name: ${paraID}`);
  }
  paragraph.getRange("Start").insertBookmark(bookmarkName);
}

function parseParaIDFromBookmarkName(bookmarkName) {
  const name = normalizeParaIdValue(bookmarkName);
  if (!name) {
    return null;
  }
  const direct = PARA_ID_PATTERN.test(name) ? name : null;
  if (direct) {
    return direct;
  }
  const hiddenMatch = name.match(/^_(\d{9})_([np])$/i);
  if (!hiddenMatch) {
    return null;
  }
  const digits = hiddenMatch[1];
  const signFlag = hiddenMatch[2].toLowerCase();
  return signFlag === "n" ? `-${digits}` : digits;
}

function isWenceParaIDBookmarkName(bookmarkName) {
  return !!parseParaIDFromBookmarkName(bookmarkName);
}

function removeWenceParaIDBookmarksFromOoxml(ooxmlString) {
  try {
    const parser = new DOMParser();
    const xmlDoc = parser.parseFromString(ooxmlString, "application/xml");
    const serializer = new XMLSerializer();
    const bookmarkStartEls = Array.from(xmlDoc.getElementsByTagNameNS(NS_W, "bookmarkStart"));
    const bookmarkIDsToRemove = new Set();
    let removedCount = 0;

    for (const bookmarkStart of bookmarkStartEls) {
      const name = getWAttr(bookmarkStart, "name");
      if (!isWenceParaIDBookmarkName(name)) {
        continue;
      }
      const id = getWAttr(bookmarkStart, "id");
      if (id) {
        bookmarkIDsToRemove.add(id);
      }
      bookmarkStart.parentNode?.removeChild(bookmarkStart);
      removedCount++;
    }

    if (bookmarkIDsToRemove.size > 0) {
      const bookmarkEndEls = Array.from(xmlDoc.getElementsByTagNameNS(NS_W, "bookmarkEnd"));
      for (const bookmarkEnd of bookmarkEndEls) {
        const id = getWAttr(bookmarkEnd, "id");
        if (bookmarkIDsToRemove.has(id)) {
          bookmarkEnd.parentNode?.removeChild(bookmarkEnd);
          removedCount++;
        }
      }
    }

    if (removedCount === 0) {
      return { changed: false, ooxml: ooxmlString, removedCount: 0 };
    }

    return { changed: true, ooxml: serializer.serializeToString(xmlDoc), removedCount };
  } catch (e) {
    return { changed: false, ooxml: ooxmlString, removedCount: 0, error: e?.message || String(e) };
  }
}

async function collectWenceParaIDBookmarkNames(context, paragraph) {
  const bookmarkResults = [];
  for (const [rangeName, includeAdjacent] of [
    ["Start", true],
    ["Whole", false],
  ]) {
    try {
      const bookmarks = paragraph.getRange(rangeName).getBookmarks(true, includeAdjacent);
      bookmarkResults.push(bookmarks);
    } catch (e) {}
  }

  if (bookmarkResults.length === 0) {
    return [];
  }

  await context.sync();
  const names = new Set();
  for (const result of bookmarkResults) {
    for (const name of result.value || []) {
      if (isWenceParaIDBookmarkName(name)) {
        names.add(name);
      }
    }
  }
  return [...names];
}

async function deleteWenceParaIDBookmarks(context, bookmarkNames) {
  if (!Array.isArray(bookmarkNames) || bookmarkNames.length === 0) {
    return 0;
  }
  if (typeof context.document.deleteBookmark !== "function") {
    console.warn(
      "[ParaID API] document.deleteBookmark is unavailable; deleted paragraphs may leave stale paraID bookmarks."
    );
    return 0;
  }

  let deletedCount = 0;
  for (const name of bookmarkNames) {
    try {
      context.document.deleteBookmark(name);
      deletedCount++;
    } catch (e) {
      console.warn("[ParaID API] deleteBookmark failed:", name, e);
    }
  }
  if (deletedCount > 0) {
    await context.sync();
  }
  return deletedCount;
}

async function ensureAllParagraphsHaveHiddenBookmarks(context) {
  const allParas = context.document.body.paragraphs;
  allParas.load("items");
  await context.sync();
  const total = allParas.items.length;
  if (total === 0) {
    return [];
  }
  return await resolveParagraphParaIDs(context, allParas.items);
}

// Word can move a zero-width bookmark at the edit boundary onto the first
// inserted paragraph (or delete it with the preceding range). Identify the
// untouched suffix before editing, without retaining a stale Word proxy.
function followingBookmark(items, ids, index) {
  if (!ids[index] || typeof items[index]?.text !== "string") return null;
  return { id: ids[index], fromEnd: items.length - index, text: items[index].text };
}

async function restoreFollowingBookmark(context, following) {
  if (!following) return;
  const updated = context.document.body.paragraphs;
  updated.load("items/text");
  await context.sync();
  const paragraph = updated.items[updated.items.length - following.fromEnd];
  if (paragraph?.text === following.text) {
    insertParagraphIDBookmark(paragraph, following.id);
    await context.sync();
  }
}

async function findParagraphIndexByParaID(context, paragraphs, targetParaID) {
  const targetID = normalizeParaID(targetParaID);
  if (!targetID || !Array.isArray(paragraphs) || paragraphs.length === 0) {
    return -1;
  }

  const scanBookmarkCandidates = async (rangeName, includeAdjacent) => {
    const bookmarkResults = [];
    for (let i = 0; i < paragraphs.length; i++) {
      try {
        const bookmarks = paragraphs[i].getRange(rangeName).getBookmarks(true, includeAdjacent);
        bookmarkResults.push({ idx: i, bookmarks });
      } catch (e) {}
    }

    if (bookmarkResults.length === 0) {
      return -1;
    }

    await context.sync();
    const matches = [];
    for (const item of bookmarkResults) {
      const names = item.bookmarks?.value || [];
      for (const name of names) {
        if (parseParaIDFromBookmarkName(name) === targetID) {
          matches.push(item.idx);
          break;
        }
      }
    }
    return matches;
  };

  const startMatches = await scanBookmarkCandidates("Start", false);
  if (startMatches.length > 0) {
    return startMatches[0];
  }

  const adjacentStartMatches = await scanBookmarkCandidates("Start", true);
  if (adjacentStartMatches.length > 0) {
    return adjacentStartMatches[adjacentStartMatches.length - 1];
  }

  const wholeMatches = await scanBookmarkCandidates("Whole", false);
  if (wholeMatches.length > 0) {
    return wholeMatches[wholeMatches.length - 1];
  }

  return -1;
}

async function resolveParagraphParaIDs(context, paragraphs, seedKnownIDs = []) {
  if (!Array.isArray(paragraphs) || paragraphs.length === 0) {
    return [];
  }

  const paraIDs = new Array(paragraphs.length).fill(null);
  const paraIDSources = new Array(paragraphs.length).fill(null);
  const contentControlResults = [];
  const startBookmarkResults = [];
  const wholeBookmarkResults = [];
  const duplicateBookmarkNamesToRemove = new Set();
  const reservedIDs = new Set(
    Array.from(seedKnownIDs instanceof Set ? seedKnownIDs : seedKnownIDs || [])
      .map((id) => normalizeParaID(id))
      .filter((id) => id)
  );
  const usedIDs = new Set();
  const legacyControlsToRemove = [];

  for (let i = 0; i < paragraphs.length; i++) {
    try {
      const contentControl = paragraphs[i].getRange("Whole").parentContentControlOrNullObject;
      contentControl.load("isNullObject,tag,title");
      contentControlResults.push({ idx: i, contentControl });
    } catch (e) {}
  }

  if (contentControlResults.length > 0) {
    await context.sync();
    for (const item of contentControlResults) {
      if (item.contentControl.isNullObject) {
        continue;
      }
      const paraID = parseParaIDFromContentControlMetadata(item.contentControl);
      if (paraID && !usedIDs.has(paraID)) {
        paraIDs[item.idx] = paraID;
        paraIDSources[item.idx] = "contentControl";
        usedIDs.add(paraID);
        reservedIDs.add(paraID);
        legacyControlsToRemove.push(item.contentControl);
      }
    }
  }

  for (let i = 0; i < paragraphs.length; i++) {
    if (paraIDs[i]) {
      continue;
    }
    try {
      const bookmarks = paragraphs[i].getRange("Start").getBookmarks(true, false);
      startBookmarkResults.push({ idx: i, bookmarks });
    } catch (e) {}
  }

  if (startBookmarkResults.length > 0) {
    await context.sync();
    for (const item of startBookmarkResults) {
      const names = item.bookmarks?.value || [];
      for (const name of names) {
        const paraID = parseParaIDFromBookmarkName(name);
        if (paraID && !usedIDs.has(paraID)) {
          paraIDs[item.idx] = paraID;
          paraIDSources[item.idx] = "bookmark";
          usedIDs.add(paraID);
          reservedIDs.add(paraID);
          break;
        }
      }
    }
  }

  for (let i = 0; i < paragraphs.length; i++) {
    try {
      const bookmarks = paragraphs[i].getRange("Whole").getBookmarks(true, false);
      wholeBookmarkResults.push({ idx: i, bookmarks });
    } catch (e) {}
  }

  if (wholeBookmarkResults.length > 0) {
    await context.sync();
    for (const item of wholeBookmarkResults) {
      const names = item.bookmarks?.value || [];
      const wenceNames = names.filter((name) => isWenceParaIDBookmarkName(name));
      let selectedName = paraIDs[item.idx]
        ? toHiddenBookmarkNameFromParaID(paraIDs[item.idx])
        : null;
      if (!paraIDs[item.idx]) {
        for (const name of names) {
          const paraID = parseParaIDFromBookmarkName(name);
          if (paraID && !usedIDs.has(paraID)) {
            paraIDs[item.idx] = paraID;
            paraIDSources[item.idx] = "bookmark";
            usedIDs.add(paraID);
            reservedIDs.add(paraID);
            selectedName = name;
            break;
          }
        }
      }
      if (selectedName) {
        duplicateBookmarkNamesToRemove.delete(selectedName);
      }
      for (const name of wenceNames) {
        if (name !== selectedName) {
          duplicateBookmarkNamesToRemove.add(name);
        }
      }
    }
  }

  const created = [];
  const migrated = [];
  for (let i = 0; i < paragraphs.length; i++) {
    if (paraIDs[i]) {
      if (paraIDSources[i] === "contentControl") {
        try {
          insertParagraphIDBookmark(paragraphs[i], paraIDs[i]);
          migrated.push({ idx: i, paraID: paraIDs[i] });
        } catch (e) {}
      }
      continue;
    }
    const paraID = createSignedNineDigitParaID(reservedIDs);
    try {
      const bookmarkName = toHiddenBookmarkNameFromParaID(paraID);
      if (!bookmarkName) {
        throw new Error(`无效 paraID 无法映射书签名: ${paraID}`);
      }
      insertParagraphIDBookmark(paragraphs[i], paraID);
      paraIDs[i] = paraID;
      reservedIDs.add(paraID);
      created.push({ idx: i, paraID });
    } catch (e) {
      console.error(`[ParaID API] 创建段落书签失败 idx=${i}, paraID=${paraID}:`, e);
    }
  }

  if (created.length > 0 || migrated.length > 0 || legacyControlsToRemove.length > 0) {
    await context.sync();
  }

  if (duplicateBookmarkNamesToRemove.size > 0) {
    const removed = await deleteWenceParaIDBookmarks(context, [...duplicateBookmarkNamesToRemove]);
    if (removed > 0) {
      console.log(`[ParaID API] removed duplicate/stale paraID bookmarks: ${removed}`);
    }
  }

  if (legacyControlsToRemove.length > 0) {
    for (const contentControl of legacyControlsToRemove) {
      try {
        contentControl.delete(false);
      } catch (e) {}
    }
    await context.sync();
    console.log(
      `[ParaID API] removed legacy paragraph content controls: ${legacyControlsToRemove.length}`
    );
  }

  if (created.length > 0) {
    console.log(`[ParaID API] 已创建段落书签 paraID 数量: ${created.length}`);
    console.log(
      "[ParaID API] 新建 paraID 示例:",
      created.slice(0, 20).map((x) => `${x.idx}:${x.paraID}`)
    );
  }

  const missingIndices = [];
  for (let i = 0; i < paraIDs.length; i++) {
    if (!paraIDs[i]) {
      missingIndices.push(i);
    }
  }
  if (missingIndices.length > 0) {
    throw new Error(
      `Office API 未返回段落书签 paraID，缺失 ${missingIndices.length} 个段落（示例相对索引: ${missingIndices
        .slice(0, 20)
        .join(", ")}）`
    );
  }

  return paraIDs;
}

function assignParagraphBookmarkID(paragraph, existingIDs, requestedID = null) {
  const preferredID = normalizeParaID(requestedID);
  const paraID =
    preferredID && !existingIDs.has(preferredID)
      ? preferredID
      : createSignedNineDigitParaID(existingIDs);
  const bookmarkName = toHiddenBookmarkNameFromParaID(paraID);
  if (!bookmarkName) {
    throw new Error(`invalid paraID bookmark name: ${paraID}`);
  }
  insertParagraphIDBookmark(paragraph, paraID);
  existingIDs.add(paraID);
  return paraID;
}

// ============== 样式去重与解析 ==============

function createStyleRegistry() {
  return {
    _maps: { p: new Map(), r: new Map(), c: new Map(), t: new Map() },
    _counts: { p: 0, r: 0, c: 0, t: 0 },
    _prefixes: { p: "pS_", r: "rS_", c: "cS_", t: "tS_" },
    styles: {},
  };
}

function registerStyle(registry, type, styleArray) {
  const key = JSON.stringify(styleArray);
  const map = registry._maps[type];
  if (map.has(key)) {
    return map.get(key);
  }
  registry._counts[type]++;
  const id = registry._prefixes[type] + registry._counts[type];
  map.set(key, id);
  registry.styles[id] = styleArray;
  return id;
}

function resolveStyle(styles, ref, defaultStyle) {
  if (!ref) return defaultStyle;
  if (Array.isArray(ref)) return ref;
  if (typeof ref === "string" && styles && styles[ref]) return styles[ref];
  return defaultStyle;
}

function deduplicateStyles(result) {
  const registry = createStyleRegistry();

  if (result.paragraphs) {
    for (const para of result.paragraphs) {
      if (para.pStyle && Array.isArray(para.pStyle)) {
        para.pStyle = registerStyle(registry, "p", para.pStyle);
      }
      if (para.runs) {
        for (const run of para.runs) {
          if (run.rStyle && Array.isArray(run.rStyle)) {
            run.rStyle = registerStyle(registry, "r", run.rStyle);
          }
        }
      }
    }
  }

  if (result.tables) {
    for (const table of result.tables) {
      if (table.tStyle && Array.isArray(table.tStyle)) {
        table.tStyle = registerStyle(registry, "t", table.tStyle);
      }
      if (table.cells) {
        for (const row of table.cells) {
          for (const cell of row) {
            if (cell.cStyle && Array.isArray(cell.cStyle)) {
              cell.cStyle = registerStyle(registry, "c", cell.cStyle);
            }
            if (cell.rStyle && Array.isArray(cell.rStyle)) {
              cell.rStyle = registerStyle(registry, "r", cell.rStyle);
            }
            if (cell.paragraphs) {
              for (const para of cell.paragraphs) {
                if (para.pStyle && Array.isArray(para.pStyle)) {
                  para.pStyle = registerStyle(registry, "p", para.pStyle);
                }
                if (para.runs) {
                  for (const run of para.runs) {
                    if (run.rStyle && Array.isArray(run.rStyle)) {
                      run.rStyle = registerStyle(registry, "r", run.rStyle);
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }

  result.styles = registry.styles;
  return result;
}

// ============== 格式转换辅助函数 ==============

function makePStyle(
  alignment,
  lineSpacing,
  indentLeft,
  indentRight,
  indentFirstLine,
  spaceBefore,
  spaceAfter,
  styleName
) {
  return [
    alignment,
    lineSpacing,
    indentLeft,
    indentRight,
    indentFirstLine,
    spaceBefore,
    spaceAfter,
    styleName,
  ];
}

function readParagraphPStyle(para) {
  let styleName = "";
  try {
    styleName = para?.style || "";
  } catch (e) {}
  return makePStyle(
    getAlignmentName(para?.alignment),
    para?.lineSpacing || 0,
    para?.leftIndent || 0,
    para?.rightIndent || 0,
    para?.firstLineIndent || 0,
    para?.spaceBefore || 0,
    para?.spaceAfter || 0,
    styleName
  );
}

function makeRStyle(
  fontName,
  fontSize,
  bold,
  italic,
  underline,
  underlineColor,
  color,
  highlight,
  strikethrough,
  superscript,
  subscript
) {
  return [
    fontName,
    fontSize,
    bold,
    italic,
    underline,
    underlineColor,
    color,
    highlight,
    strikethrough,
    superscript,
    subscript,
  ];
}

function makeCStyle(rowSpan, colSpan, alignment, verticalAlignment) {
  return [rowSpan, colSpan, alignment, verticalAlignment];
}

/**
 * Office.js 对齐枚举 -> 名称
 */
function getAlignmentName(alignment) {
  if (typeof alignment === "string") {
    const lower = alignment.toLowerCase();
    if (
      ["left", "center", "centered", "right", "justify", "justified", "distributed"].includes(lower)
    ) {
      return lower === "distributed" ? "distribute" : lower;
    }
  }
  const map = {
    Left: "left",
    Center: "center",
    Centered: "center",
    Right: "right",
    Justified: "justify",
    Justify: "justify",
    Distributed: "distribute",
    0: "left",
    1: "center",
    2: "right",
    3: "justify",
    4: "distribute",
  };
  return map[alignment] || "left";
}

function getAlignmentValue(alignment) {
  const map = {
    left: "Left",
    center: "Centered",
    centered: "Centered",
    right: "Right",
    justify: "Justified",
    justified: "Justified",
    distribute: "Distributed",
  };
  return map[alignment] || "Left";
}

function getVerticalAlignmentName(alignment) {
  if (typeof alignment === "string") {
    const lower = alignment.toLowerCase();
    if (["top", "center", "bottom"].includes(lower)) return lower;
  }
  const map = { Top: "top", Center: "center", Bottom: "bottom" };
  return map[alignment] || "center";
}

function getVerticalAlignmentValue(alignment) {
  const map = { top: "Top", center: "Center", bottom: "Bottom" };
  return map[alignment] || "Center";
}

/**
 * Office.js 下划线枚举 -> 数值
 */
function getUnderlineValue(underlineType) {
  if (typeof underlineType === "number") return underlineType;
  const map = {
    None: 0,
    Single: 1,
    Double: 3,
    Dotted: 4,
    Thick: 6,
    DottedHeavy: 7,
    Wave: 11,
    WavyHeavy: 27,
  };
  return map[underlineType] || 0;
}

function getUnderlineType(value) {
  if (typeof value === "string") return value;
  const map = {
    0: "None",
    1: "Single",
    3: "Double",
    4: "Dotted",
    6: "Thick",
    7: "DottedHeavy",
    11: "Wave",
    27: "WavyHeavy",
  };
  return map[value] || "None";
}

/**
 * Office.js 高亮颜色枚举 -> 数值
 */
function getHighlightValue(highlightColor) {
  if (typeof highlightColor === "number") return highlightColor;
  const map = {
    NoHighlight: 0,
    Black: 1,
    Blue: 2,
    Turquoise: 3,
    BrightGreen: 4,
    Pink: 5,
    Red: 6,
    Yellow: 7,
    DarkBlue: 9,
    Teal: 10,
    Green: 11,
    Violet: 12,
    DarkRed: 13,
    DarkYellow: 14,
    Gray50: 15,
    Gray25: 16,
  };
  return map[highlightColor] || 0;
}

function getHighlightColor(value) {
  if (typeof value === "string") return value;
  const map = {
    0: null,
    1: "Black",
    2: "Blue",
    3: "Turquoise",
    4: "BrightGreen",
    5: "Pink",
    6: "Red",
    7: "Yellow",
    9: "DarkBlue",
    10: "Teal",
    11: "Green",
    12: "Violet",
    13: "DarkRed",
    14: "DarkYellow",
    15: "Gray50",
    16: "Gray25",
  };
  return map[value] || null;
}

function isEmptyParagraph(para) {
  return !!(para && Array.isArray(para.runs) && para.runs.length === 0);
}

function cleanText(text) {
  if (!text) return "";
  return text
    .replace(/\u0007/g, "")
    .replace(/\f/g, "")
    .replace(/\r$/, "");
}

function cleanCellText(text) {
  if (!text) return "";
  return text.replace(/[\r\n\u0007\u0001]+$/g, "");
}

// ============== 图片路径（与 WPS docxJsonConverter 对齐）==============

function isLikelyAbsolutePath(path) {
  if (!path) {
    return false;
  }
  return path.startsWith("/") || path.startsWith("\\\\") || /^[A-Za-z]:[\\/]/.test(path);
}

/**
 * 与 WPS 一致：优先 __WENCE_TEMP_DIR__ / localStorage，否则无桌面宿主时退回 /tmp（仅用于拼 project 根路径）。
 */
function getImageExportTempDir() {
  let dir = "";

  try {
    if (typeof window.__WENCE_TEMP_DIR__ === "string" && window.__WENCE_TEMP_DIR__.trim()) {
      dir = window.__WENCE_TEMP_DIR__.trim();
    }
  } catch (e) {}

  if (!dir) {
    try {
      const cached = localStorage.getItem("wence_temp_dir");
      if (cached && cached.trim()) {
        dir = cached.trim();
      }
    } catch (e) {}
  }

  if (!dir) {
    dir = "/tmp";
  }

  let normalized = dir.replace(/\\/g, "/").replace(/[/]+$/, "");

  if (normalized.includes("/wence_data/temp")) {
    normalized = normalized.replace("/wence_data/temp", "/wence_data/project/temp");
    try {
      window.__WENCE_TEMP_DIR__ = normalized;
    } catch (e) {}
    try {
      localStorage.setItem("wence_temp_dir", normalized);
    } catch (e) {}
  }

  return normalized;
}

function getProjectDataDirFromTempDir() {
  const tempDir = getImageExportTempDir().replace(/\\/g, "/");
  if (/\/temp$/i.test(tempDir)) {
    return tempDir.replace(/\/temp$/i, "");
  }
  return "";
}

function normalizeFileUrlToLocalPath(fileUrl) {
  try {
    const u = new URL(fileUrl);
    let normalized = decodeURIComponent(u.pathname || "");
    if (u.host) {
      normalized = `//${u.host}${normalized}`;
    }
    if (/^\/[A-Za-z]:\//.test(normalized)) {
      normalized = normalized.slice(1);
    }
    return normalized;
  } catch (e) {
    return String(fileUrl || "").replace(/^file:\/\//i, "");
  }
}

/**
 * 规范化图片 url/路径：支持 http(s)、data:、file:、绝对路径、以及相对 wence_data/project 的路径。
 */
function resolveImagePathForInsert(pathValue) {
  const rawPath = String(pathValue || "").trim();
  if (!rawPath) {
    return "";
  }

  if (/^https?:\/\//i.test(rawPath)) {
    return rawPath;
  }

  let normalized = rawPath;
  if (/^file:\/\//i.test(normalized)) {
    normalized = normalizeFileUrlToLocalPath(normalized);
  }

  normalized = normalized.replace(/\\/g, "/");

  if (!isLikelyAbsolutePath(normalized) && !/^data:image\//i.test(normalized)) {
    const projectDir = getProjectDataDirFromTempDir();
    if (projectDir) {
      normalized = `${projectDir}/${normalized.replace(/^\.?\//, "")}`;
    }
  }

  return normalized;
}

function getBackendBaseURL() {
  return globalThis.window?.__WENCE_API_BASE__ || officeOrigin;
}

function getProjectRelativePath(absPath) {
  const normalized = String(absPath || "").replace(/\\/g, "/");
  if (!normalized) {
    return "";
  }

  if (normalized.startsWith("uploads/") || normalized.startsWith("temp/")) {
    return normalized;
  }

  const lower = normalized.toLowerCase();
  const marker = "/wence_data/project/";
  const idx = lower.lastIndexOf(marker);
  if (idx >= 0) {
    return normalized.slice(idx + marker.length);
  }

  return "";
}

function buildBackendFileUrl(pathValue) {
  const rel = getProjectRelativePath(pathValue);
  if (!rel) {
    return "";
  }
  const baseURL = getBackendBaseURL();
  return `${baseURL}/api/chat/file?path=${encodeURIComponent(rel)}`;
}

/**
 * 将 InlinePicture 保存到与 WPS 相同的 project/temp 目录，返回本地文件路径。
 */
async function exportImageToTemp(pic, context) {
  try {
    pic.load("width,height,altTextTitle,altTextDescription");
    await context.sync();
    const b64Result = pic.getBase64ImageSrc();
    await context.sync();
    const v = b64Result.value;
    if (!v || typeof v !== "string") {
      return { saved: false };
    }
    const bytes = Uint8Array.from(atob(v), char => char.charCodeAt(0));
    const form = new FormData();
    form.append("file", new Blob([bytes], { type: "image/png" }), "word-image.png");
    const response = await fetch(`${getBackendBaseURL()}/api/chat/image`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) throw new Error(`图片保存失败: HTTP ${response.status}`);
    const image = await response.json();
    if (!image.saved || !isLikelyAbsolutePath(image.url)) {
      throw new Error("图片保存接口未返回本地文件路径");
    }
    return {
      url: image.url.replace(/\\/g, "/"),
      saved: true,
      width: pic.width,
      height: pic.height,
      altText: pic.altTextTitle || pic.altTextDescription || "",
    };
  } catch (e) {
    console.warn("[exportImageToTemp] Office InlinePicture 导出失败:", e);
    return { saved: false };
  }
}

/**
 * 把段落内嵌入式图片接到 runs 末尾（与 WPS 在段末挂图片 run 的行为一致）。
 */
async function appendParagraphInlinePictureRuns(runs, para, context) {
  try {
    const pics = para.inlinePictures;
    pics.load("items");
    await context.sync();
    if (!pics.items || pics.items.length === 0) {
      return;
    }
    for (const pic of pics.items) {
      const info = await exportImageToTemp(pic, context);
      if (!info.saved || !info.url) {
        continue;
      }
      runs.push({
        type: "inline",
        url: info.url,
        width: info.width ?? null,
        height: info.height ?? null,
        left: null,
        top: null,
        wrapType: null,
        altText: info.altText || "",
      });
    }
  } catch (e) {
    console.warn("[appendParagraphInlinePictureRuns]", e);
  }
}

function uint8ArrayToBase64(bytes) {
  let binary = "";
  const len = bytes.byteLength;
  for (let i = 0; i < len; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

/**
 * 为 insertInlinePictureFromBase64 准备纯 base64（不含 data: 前缀）。
 */
async function loadImageAsBase64ForInsert(url) {
  const raw = String(url || "").trim();
  if (!raw) {
    return "";
  }

  const dataMatch = raw.match(/^data:image\/[a-zA-Z0-9.+-]+;base64,(.+)$/i);
  if (dataMatch) {
    return dataMatch[1].replace(/\s/g, "");
  }

  if (/^https?:\/\//i.test(raw)) {
    try {
      const res = await fetch(raw);
      if (!res.ok) {
        console.warn("[loadImageAsBase64ForInsert] HTTP", res.status, raw);
        return "";
      }
      const buf = await res.arrayBuffer();
      return uint8ArrayToBase64(new Uint8Array(buf));
    } catch (e) {
      console.warn("[loadImageAsBase64ForInsert] 拉取网络图片失败:", e);
      return "";
    }
  }

  const path = resolveImagePathForInsert(raw);
  if (!path || /^data:image\//i.test(path)) {
    return "";
  }

  const backendUrl = buildBackendFileUrl(path);
  if (backendUrl) {
    try {
      const res = await fetch(backendUrl);
      if (!res.ok) {
        console.warn("[loadImageAsBase64ForInsert] HTTP", res.status, backendUrl);
        return "";
      }
      const buf = await res.arrayBuffer();
      return uint8ArrayToBase64(new Uint8Array(buf));
    } catch (e) {
      console.warn("[loadImageAsBase64ForInsert] 拉取本地图片失败:", e);
      return "";
    }
  }

  console.warn(
    "[loadImageAsBase64ForInsert] Office 加载项无法直接读取本地文件，请使用 http(s) 或 data: URL:",
    path
  );
  return "";
}

const MATH_FONT_KEYWORDS = ["cambria math", "dejavu math", "tex gyre", "stix", "latin modern math"];

const MATH_SYMBOL_TO_LATEX = {
  "\u221e": "\\infty",
  "\u2211": "\\sum",
  "\u220f": "\\prod",
  "\u222b": "\\int",
  "\u221a": "\\sqrt",
  "\u00d7": "\\times",
  "\u00f7": "\\div",
  "\u00b1": "\\pm",
  "\u2213": "\\mp",
  "\u2264": "\\le",
  "\u2265": "\\ge",
  "\u2260": "\\ne",
  "\u2248": "\\approx",
  "\u2261": "\\equiv",
  "\u00b7": "\\cdot",
  "\u22c5": "\\cdot",
  "\u03b1": "\\alpha",
  "\u03b2": "\\beta",
  "\u03b3": "\\gamma",
  "\u03b4": "\\delta",
  "\u03b5": "\\epsilon",
  "\u03b8": "\\theta",
  "\u03bb": "\\lambda",
  "\u03bc": "\\mu",
  "\u03c0": "\\pi",
  "\u03c1": "\\rho",
  "\u03c3": "\\sigma",
  "\u03c6": "\\phi",
  "\u03c9": "\\omega",
  "\u0393": "\\Gamma",
  "\u0394": "\\Delta",
  "\u0398": "\\Theta",
  "\u039b": "\\Lambda",
  "\u03a0": "\\Pi",
  "\u03a3": "\\Sigma",
  "\u03a6": "\\Phi",
  "\u03a9": "\\Omega",
  "\u2212": "-",
};

const SUPERSCRIPT_CHAR_MAP = {
  "\u2070": "0",
  "\u00b9": "1",
  "\u00b2": "2",
  "\u00b3": "3",
  "\u2074": "4",
  "\u2075": "5",
  "\u2076": "6",
  "\u2077": "7",
  "\u2078": "8",
  "\u2079": "9",
  "\u207a": "+",
  "\u207b": "-",
  "\u207c": "=",
  "\u207d": "(",
  "\u207e": ")",
  "\u207f": "n",
  "\u1d43": "a",
  "\u1d47": "b",
  "\u1d9c": "c",
  "\u1d48": "d",
  "\u1d49": "e",
  "\u1da0": "f",
  "\u1d4d": "g",
  "\u02b0": "h",
  "\u2071": "i",
  "\u02b2": "j",
  "\u1d4f": "k",
  "\u02e1": "l",
  "\u1d50": "m",
  "\u1d52": "o",
  "\u1d56": "p",
  "\u02b3": "r",
  "\u02e2": "s",
  "\u1d57": "t",
  "\u1d58": "u",
  "\u1d5b": "v",
  "\u02b7": "w",
  "\u02e3": "x",
  "\u02b8": "y",
  "\u1dbb": "z",
};

const SUBSCRIPT_CHAR_MAP = {
  "\u2080": "0",
  "\u2081": "1",
  "\u2082": "2",
  "\u2083": "3",
  "\u2084": "4",
  "\u2085": "5",
  "\u2086": "6",
  "\u2087": "7",
  "\u2088": "8",
  "\u2089": "9",
  "\u208a": "+",
  "\u208b": "-",
  "\u208c": "=",
  "\u208d": "(",
  "\u208e": ")",
  "\u2090": "a",
  "\u2091": "e",
  "\u2092": "o",
  "\u2093": "x",
  "\u2094": "schwa",
  "\u2095": "h",
  "\u2096": "k",
  "\u2097": "l",
  "\u2098": "m",
  "\u2099": "n",
  "\u209a": "p",
  "\u209b": "s",
  "\u209c": "t",
};

function isMathFont(fontName) {
  if (!fontName) {
    return false;
  }
  const normalized = String(fontName).toLowerCase();
  return MATH_FONT_KEYWORDS.some((keyword) => normalized.includes(keyword));
}

function containsMathUnicode(text) {
  if (!text) {
    return false;
  }
  return /[\u2200-\u22ff\u27c0-\u27ef\u2980-\u29ff\u2a00-\u2aff\u2070-\u209f]|[\ud835\udc00-\ud835\udfff]/u.test(
    text
  );
}

function stripMathDelimiters(text) {
  let value = (text || "").trim();
  if (!value) {
    return "";
  }
  if (value.startsWith("$$") && value.endsWith("$$") && value.length > 4) {
    value = value.slice(2, -2).trim();
  } else if (value.startsWith("$") && value.endsWith("$") && value.length > 2) {
    value = value.slice(1, -1).trim();
  } else if (value.startsWith("\\(") && value.endsWith("\\)") && value.length > 4) {
    value = value.slice(2, -2).trim();
  } else if (value.startsWith("\\[") && value.endsWith("\\]") && value.length > 4) {
    value = value.slice(2, -2).trim();
  }
  return value;
}

function convertScriptCharsToLatex(text, scriptMap, marker) {
  let result = "";
  let buffer = "";

  for (const ch of text) {
    const mapped = scriptMap[ch];
    if (mapped) {
      buffer += mapped;
      continue;
    }

    if (buffer) {
      result += `${marker}{${buffer}}`;
      buffer = "";
    }
    result += ch;
  }

  if (buffer) {
    result += `${marker}{${buffer}}`;
  }

  return result;
}

function replaceMathSymbolsWithLatex(text) {
  let value = text;
  for (const [symbol, latex] of Object.entries(MATH_SYMBOL_TO_LATEX)) {
    value = value.split(symbol).join(latex);
  }
  return value;
}

function repairCommonFormulaPatterns(text) {
  let value = text;

  value = value
    .replace(/\s*\(\s*/g, "(")
    .replace(/\s*\)\s*/g, ")")
    .replace(/\s*\-\s*/g, "-")
    .replace(/\s*=\s*/g, "=")
    .replace(/\s+!/g, "!")
    .replace(/\s*\^\s*/g, "^")
    .replace(/\s*_\s*/g, "_");

  value = value.replace(/([A-Za-z])\(n\)\(([A-Za-z])\)/g, "$1^{(n)}($2)");
  value = value.replace(/\(x-a\)\s*n\b/g, "(x-a)^n");

  if (!/\\sum/.test(value)) {
    value = value.replace(/n=0\s*\\infty/g, "\\sum_{n=0}^{\\infty}");
    value = value.replace(/\bn=0\s*\\infty/g, "\\sum_{n=0}^{\\infty}");
  }

  value = value.replace(/\\sum\s*\{?\s*n\s*=\s*0\s*\}?\s*\^?\s*\\infty/g, "\\sum_{n=0}^{\\infty}");

  if (/f\^\{\(n\)\}\(a\)/.test(value) && /n!/.test(value) && !/\\frac\{/.test(value)) {
    value = value.replace(/f\^\{\(n\)\}\(a\)\s*n!/g, "\\frac{f^{(n)}(a)}{n!}");
  }

  value = value
    .replace(/\(\s*x\s*\)/g, "(x)")
    .replace(/\(\s*a\s*\)/g, "(a)")
    .replace(/\(\s*n\s*\)/g, "(n)")
    .replace(/\s+/g, " ")
    .trim();

  return value;
}

function normalizeFormulaTextToLatex(text) {
  let value = stripMathDelimiters((text || "").replace(/[\r\n\f]+/g, " ").trim());
  if (!value) {
    return "";
  }

  value = value.normalize("NFKD");
  value = replaceMathSymbolsWithLatex(value);
  value = convertScriptCharsToLatex(value, SUPERSCRIPT_CHAR_MAP, "^");
  value = convertScriptCharsToLatex(value, SUBSCRIPT_CHAR_MAP, "_");
  value = repairCommonFormulaPatterns(value);
  value = value.replace(/\s+/g, " ").trim();

  value = value.replace(/\\sum\s*([a-zA-Z]\s*=\s*[^\\\s]+)\s*\\infty/g, "\\sum_{$1}^{\\infty}");
  value = value.replace(
    /\\sum_\{\s*([a-zA-Z])\s*=\s*([^}]+)\s*\}\^\{\s*\\infty\s*\}/g,
    "\\sum_{$1=$2}^{\\infty}"
  );

  return value;
}

function normalizeParsedRun(run) {
  if (!run || !run.text) {
    return run;
  }

  const text = run.text;
  const rStyle = run.rStyle || DEFAULT_RSTYLE;
  const fontName = rStyle[RSTYLE.FONT_NAME] || "";
  const hasLatexSyntax =
    /\\[a-zA-Z]+/.test(text) ||
    /[_^]\{?[^\s]/.test(text) ||
    /^\$\$?[\s\S]+\$\$?$/.test(text.trim());

  if (!hasLatexSyntax && !isMathFont(fontName) && !containsMathUnicode(text)) {
    return run;
  }

  const latexText = normalizeFormulaTextToLatex(text);
  if (!latexText) {
    return run;
  }

  return {
    ...run,
    text: latexText,
    isFormula: true,
    formulaFormat: "latex",
  };
}

function ensureRunsHaveFontName(runs, fallbackFontName = "") {
  if (!Array.isArray(runs) || runs.length === 0) {
    return runs;
  }
  const fallback = String(fallbackFontName || "").trim() || DEFAULT_FALLBACK_FONT_NAME;
  for (const run of runs) {
    if (!run || !Array.isArray(run.rStyle)) {
      continue;
    }
    const current = String(run.rStyle[RSTYLE.FONT_NAME] || "").trim();
    if (!current) {
      run.rStyle[RSTYLE.FONT_NAME] = fallback;
    }
  }
  return runs;
}

// ============== OOXML 解析辅助函数 ==============

const NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const NS_M = "http://schemas.openxmlformats.org/officeDocument/2006/math";

/**
 * 判断字符是否为 CJK（中日韩）字符
 */
function isCJK(ch) {
  const code = ch.codePointAt(0);
  return (
    (code >= 0x4e00 && code <= 0x9fff) || // CJK 统一汉字
    (code >= 0x3400 && code <= 0x4dbf) || // CJK 扩展A
    (code >= 0x20000 && code <= 0x2a6df) || // CJK 扩展B
    (code >= 0x2a700 && code <= 0x2b73f) || // CJK 扩展C
    (code >= 0x2b740 && code <= 0x2b81f) || // CJK 扩展D
    (code >= 0xf900 && code <= 0xfaff) || // CJK 兼容汉字
    (code >= 0x3000 && code <= 0x303f) || // CJK 符号和标点
    (code >= 0xff00 && code <= 0xffef) || // 全角字符
    (code >= 0x3040 && code <= 0x309f) || // 平假名
    (code >= 0x30a0 && code <= 0x30ff) || // 片假名
    (code >= 0xac00 && code <= 0xd7af) // 韩文音节
  );
}

/**
 * 将混合脚本文本按 CJK / Latin 拆分为多个段，每段使用对应字体
 * 空格和标点跟随相邻的主要脚本
 *
 * @param {string} text - 文本
 * @param {string} fontAscii - 拉丁字符字体
 * @param {string} fontEastAsia - CJK 字符字体
 * @returns {Array<{text: string, font: string}>}
 */
function splitByScript(text, fontAscii, fontEastAsia) {
  if (!text) return [];

  const segments = [];
  let currentText = "";
  let currentIsCJK = null; // null = undetermined (for leading spaces/punctuation)

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];

    if (isCJK(ch)) {
      // CJK character
      if (currentIsCJK === false && currentText) {
        segments.push({ text: currentText, font: fontAscii });
        currentText = "";
      }
      currentIsCJK = true;
      currentText += ch;
    } else if (/[a-zA-Z0-9]/.test(ch)) {
      // Latin alphanumeric
      if (currentIsCJK === true && currentText) {
        segments.push({ text: currentText, font: fontEastAsia });
        currentText = "";
      }
      currentIsCJK = false;
      currentText += ch;
    } else {
      // Space, punctuation, etc. - attach to current segment
      currentText += ch;
    }
  }

  if (currentText) {
    const font =
      currentIsCJK === false ? fontAscii : currentIsCJK === true ? fontEastAsia : fontAscii;
    segments.push({ text: currentText, font });
  }

  return segments;
}

/**
 * 从 OOXML 元素上获取 w: 命名空间属性值
 */
function getWAttr(element, attrName) {
  return element.getAttributeNS(NS_W, attrName) || element.getAttribute("w:" + attrName) || "";
}

/**
 * 从段落 OOXML 中解析 runs（精确获取 Word 内部的格式化文本块边界）
 * 用于解决 getTextRanges 无法按格式拆分文本的问题
 *
 * @param {string} ooxmlString - paragraph.getOoxml() 返回的 OOXML 字符串
 * @returns {Array|null} - runs 数组（含 text 和 rStyle），解析失败时返回 null
 */
function parseRunsFromOoxml(ooxmlString) {
  try {
    const parser = new DOMParser();
    const xmlDoc = parser.parseFromString(ooxmlString, "application/xml");

    // 找到 <w:p> 段落元素
    const pElements = xmlDoc.getElementsByTagNameNS(NS_W, "p");
    if (pElements.length === 0) return null;
    const paragraphEl = pElements[0];

    // === 解析主题字体映射 ===
    const NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main";
    const themeFonts = { majorLatin: "", majorEastAsia: "", minorLatin: "", minorEastAsia: "" };
    try {
      const themeElements = xmlDoc.getElementsByTagNameNS(NS_A, "theme");
      if (themeElements.length > 0) {
        const fontScheme = themeElements[0].getElementsByTagNameNS(NS_A, "fontScheme")[0];
        if (fontScheme) {
          const majorFont = fontScheme.getElementsByTagNameNS(NS_A, "majorFont")[0];
          if (majorFont) {
            const latin = majorFont.getElementsByTagNameNS(NS_A, "latin")[0];
            if (latin) themeFonts.majorLatin = latin.getAttribute("typeface") || "";
            const ea = majorFont.getElementsByTagNameNS(NS_A, "ea")[0];
            if (ea) themeFonts.majorEastAsia = ea.getAttribute("typeface") || "";
          }
          const minorFont = fontScheme.getElementsByTagNameNS(NS_A, "minorFont")[0];
          if (minorFont) {
            const latin = minorFont.getElementsByTagNameNS(NS_A, "latin")[0];
            if (latin) themeFonts.minorLatin = latin.getAttribute("typeface") || "";
            const ea = minorFont.getElementsByTagNameNS(NS_A, "ea")[0];
            if (ea) themeFonts.minorEastAsia = ea.getAttribute("typeface") || "";
          }
        }
      }
    } catch (e) {}

    /**
     * 解析主题字体引用为具体字体名
     */
    function resolveThemeFont(themeRef) {
      if (!themeRef) return "";
      const map = {
        majorHAnsi: themeFonts.majorLatin,
        majorAscii: themeFonts.majorLatin,
        majorEastAsia: themeFonts.majorEastAsia,
        minorHAnsi: themeFonts.minorLatin,
        minorAscii: themeFonts.minorLatin,
        minorEastAsia: themeFonts.minorEastAsia,
      };
      return map[themeRef] || "";
    }

    // === 构建样式继承链：docDefaults → 段落样式的 rPr → run 自身 rPr ===

    /**
     * 从 rPr 元素提取格式属性为对象
     * 同时处理直接字体名和主题字体引用
     */
    function extractRprProps(rPr) {
      if (!rPr) return {};
      const props = {};

      const rFonts = rPr.getElementsByTagNameNS(NS_W, "rFonts")[0];
      if (rFonts) {
        // 直接字体名
        const directAscii = getWAttr(rFonts, "ascii");
        const directEastAsia = getWAttr(rFonts, "eastAsia");
        const directHAnsi = getWAttr(rFonts, "hAnsi");
        const directCs = getWAttr(rFonts, "cs");

        // 主题字体引用
        const themeAscii = getWAttr(rFonts, "asciiTheme");
        const themeEastAsia = getWAttr(rFonts, "eastAsiaTheme");
        const themeHAnsi = getWAttr(rFonts, "hAnsiTheme");
        const themeCs = getWAttr(rFonts, "cstheme");

        // 直接字体名优先，否则从主题解析
        props.fontAscii = directAscii || resolveThemeFont(themeAscii) || "";
        props.fontEastAsia = directEastAsia || resolveThemeFont(themeEastAsia) || "";
        props.fontHAnsi = directHAnsi || resolveThemeFont(themeHAnsi) || "";
        props.fontCs = directCs || resolveThemeFont(themeCs) || "";
      }

      const sz = rPr.getElementsByTagNameNS(NS_W, "sz")[0];
      if (sz) {
        const val = getWAttr(sz, "val");
        if (val) props.fontSize = parseInt(val, 10) / 2;
      }
      if (!props.fontSize) {
        const szCs = rPr.getElementsByTagNameNS(NS_W, "szCs")[0];
        if (szCs) {
          const val = getWAttr(szCs, "val");
          if (val) props.fontSize = parseInt(val, 10) / 2;
        }
      }

      const bEl = rPr.getElementsByTagNameNS(NS_W, "b")[0];
      if (bEl) {
        const val = getWAttr(bEl, "val");
        props.bold = val !== "0" && val !== "false";
      }

      const iEl = rPr.getElementsByTagNameNS(NS_W, "i")[0];
      if (iEl) {
        const val = getWAttr(iEl, "val");
        props.italic = val !== "0" && val !== "false";
      }

      const uEl = rPr.getElementsByTagNameNS(NS_W, "u")[0];
      if (uEl) {
        const uVal = getWAttr(uEl, "val");
        const uMap = {
          single: 1,
          double: 3,
          dotted: 4,
          thick: 6,
          dottedHeavy: 7,
          wave: 11,
          wavyHeavy: 27,
        };
        props.underline = uMap[uVal] || (uVal && uVal !== "none" ? 1 : 0);
        const uColor = getWAttr(uEl, "color");
        if (uColor && uColor !== "auto") props.underlineColor = "#" + uColor;
      }

      const colorEl = rPr.getElementsByTagNameNS(NS_W, "color")[0];
      if (colorEl) {
        const colorVal = getWAttr(colorEl, "val");
        if (colorVal && colorVal !== "auto") props.color = "#" + colorVal;
      }

      const hlEl = rPr.getElementsByTagNameNS(NS_W, "highlight")[0];
      if (hlEl) {
        const hlVal = getWAttr(hlEl, "val");
        const hlMap = {
          black: 1,
          blue: 2,
          cyan: 3,
          green: 4,
          magenta: 5,
          red: 6,
          yellow: 7,
          darkBlue: 9,
          teal: 10,
          darkGreen: 11,
          darkMagenta: 12,
          darkRed: 13,
          darkYellow: 14,
          darkGray: 15,
          lightGray: 16,
        };
        props.highlight = hlMap[hlVal] || 0;
      }

      const strikeEl = rPr.getElementsByTagNameNS(NS_W, "strike")[0];
      if (strikeEl) {
        const val = getWAttr(strikeEl, "val");
        props.strikethrough = val !== "0" && val !== "false";
      }

      const vertAlignEl = rPr.getElementsByTagNameNS(NS_W, "vertAlign")[0];
      if (vertAlignEl) {
        const val = getWAttr(vertAlignEl, "val");
        if (val === "superscript") props.superscript = true;
        if (val === "subscript") props.subscript = true;
      }

      return props;
    }

    // 1. 从 <w:docDefaults> 提取默认 run 属性
    let defaultProps = {};
    try {
      const docDefaults = xmlDoc.getElementsByTagNameNS(NS_W, "docDefaults")[0];
      if (docDefaults) {
        const rPrDefault = docDefaults.getElementsByTagNameNS(NS_W, "rPrDefault")[0];
        if (rPrDefault) {
          const rPr = rPrDefault.getElementsByTagNameNS(NS_W, "rPr")[0];
          defaultProps = extractRprProps(rPr);
        }
      }
    } catch (e) {}

    // 2. 获取段落应用的样式名，从 <w:styles> 中找到该样式的 rPr
    let styleProps = {};
    try {
      const pPr = paragraphEl.getElementsByTagNameNS(NS_W, "pPr")[0];
      if (pPr) {
        // 段落样式名
        const pStyleEl = pPr.getElementsByTagNameNS(NS_W, "pStyle")[0];
        const paraStyleId = pStyleEl ? getWAttr(pStyleEl, "val") : "";

        // 段落自身 pPr 里的 rPr（段落级默认 run 格式）
        const pPrRpr = pPr.getElementsByTagNameNS(NS_W, "rPr")[0];
        if (pPrRpr) {
          styleProps = { ...styleProps, ...extractRprProps(pPrRpr) };
        }

        // 从 <w:styles> 中查找样式定义
        if (paraStyleId) {
          const stylesEl = xmlDoc.getElementsByTagNameNS(NS_W, "styles")[0];
          if (stylesEl) {
            const styleEls = stylesEl.getElementsByTagNameNS(NS_W, "style");
            for (let s = 0; s < styleEls.length; s++) {
              const sId = getWAttr(styleEls[s], "styleId");
              if (sId === paraStyleId) {
                // 样式中的 rPr
                const sRpr = styleEls[s].getElementsByTagNameNS(NS_W, "rPr")[0];
                if (sRpr) {
                  // 样式定义的优先级低于段落 pPr 中的 rPr，先设置样式，再覆盖
                  const sProps = extractRprProps(sRpr);
                  styleProps = { ...sProps, ...styleProps };
                }

                // 如果样式有 basedOn，递归查找父样式
                const basedOnEl = styleEls[s].getElementsByTagNameNS(NS_W, "basedOn")[0];
                if (basedOnEl) {
                  const baseId = getWAttr(basedOnEl, "val");
                  if (baseId) {
                    for (let b = 0; b < styleEls.length; b++) {
                      if (getWAttr(styleEls[b], "styleId") === baseId) {
                        const baseRpr = styleEls[b].getElementsByTagNameNS(NS_W, "rPr")[0];
                        if (baseRpr) {
                          const baseProps = extractRprProps(baseRpr);
                          // 父样式优先级最低
                          styleProps = { ...baseProps, ...styleProps };
                        }
                        break;
                      }
                    }
                  }
                }
                break;
              }
            }
          }
        }
      }
    } catch (e) {}

    // 3. 合并继承链：docDefaults → 样式 → (run自身在processRunElement中覆盖)
    const inheritedProps = { ...defaultProps, ...styleProps };

    const runs = [];

    function pushNormalizedRun(run) {
      const normalized = normalizeParsedRun(run);
      if (!normalized || !normalized.text) {
        return;
      }
      runs.push(normalized);
    }

    function processMathElement(mathElement) {
      if (!mathElement) return;
      const mTextElements = mathElement.getElementsByTagNameNS(NS_M, "t");
      let rawMathText = "";
      for (let i = 0; i < mTextElements.length; i++) {
        rawMathText += mTextElements[i].textContent || "";
      }
      rawMathText = cleanCellText(rawMathText);
      if (!rawMathText) return;

      const latexText = normalizeFormulaTextToLatex(rawMathText) || rawMathText;
      pushNormalizedRun({
        text: latexText,
        rStyle: makeRStyle(
          "Cambria Math",
          12,
          false,
          true,
          0,
          "#000000",
          "#000000",
          0,
          false,
          false,
          false
        ),
        isFormula: true,
        formulaFormat: "latex",
      });
    }

    // 遍历段落的子节点，处理 w:r 和 w:hyperlink 中的 w:r
    function processRunElement(wRun) {
      let text = "";
      // 收集 <w:t> 文本
      const tElements = wRun.getElementsByTagNameNS(NS_W, "t");
      for (let j = 0; j < tElements.length; j++) {
        text += tElements[j].textContent || "";
      }
      // 收集 <m:t> 文本（公式 OMML）
      const mTextElements = wRun.getElementsByTagNameNS(NS_M, "t");
      for (let j = 0; j < mTextElements.length; j++) {
        text += mTextElements[j].textContent || "";
      }
      // 收集 <w:tab> 制表符
      const tabElements = wRun.getElementsByTagNameNS(NS_W, "tab");
      if (tabElements.length > 0) {
        text += "\t";
      }

      // 清理文本
      text = text.replace(/[\r\n\f\u0007]+$/g, "");
      if (!text) return;

      // 读取 run 自身格式属性
      const rPr = wRun.getElementsByTagNameNS(NS_W, "rPr")[0];
      const runProps = extractRprProps(rPr);

      // 合并：继承属性 → run 自身属性（run 自身优先）
      const merged = { ...inheritedProps, ...runProps };

      // 获取不同脚本的字体
      const fontAscii = merged.fontAscii || merged.fontHAnsi || "";
      const fontEastAsia = merged.fontEastAsia || "";
      const fontCs = merged.fontCs || "";
      const baseFontProps = {
        fontSize: merged.fontSize || 12,
        bold: !!merged.bold,
        italic: !!merged.italic,
        underline: merged.underline || 0,
        underlineColor: merged.underlineColor || "#000000",
        color: merged.color || "#000000",
        highlight: merged.highlight || 0,
        strikethrough: !!merged.strikethrough,
        superscript: !!merged.superscript,
        subscript: !!merged.subscript,
      };

      // 如果中英文字体不同且文本包含混合脚本，按脚本拆分 run
      if (fontAscii && fontEastAsia && fontAscii !== fontEastAsia) {
        const segments = splitByScript(text, fontAscii, fontEastAsia);
        for (const seg of segments) {
          pushNormalizedRun({
            text: seg.text,
            rStyle: makeRStyle(
              seg.font,
              baseFontProps.fontSize,
              baseFontProps.bold,
              baseFontProps.italic,
              baseFontProps.underline,
              baseFontProps.underlineColor,
              baseFontProps.color,
              baseFontProps.highlight,
              baseFontProps.strikethrough,
              baseFontProps.superscript,
              baseFontProps.subscript
            ),
          });
        }
      } else {
        // 字体相同或只有一种，直接使用
        const fontName = fontAscii || fontEastAsia || fontCs || "";
        pushNormalizedRun({
          text,
          rStyle: makeRStyle(
            fontName,
            baseFontProps.fontSize,
            baseFontProps.bold,
            baseFontProps.italic,
            baseFontProps.underline,
            baseFontProps.underlineColor,
            baseFontProps.color,
            baseFontProps.highlight,
            baseFontProps.strikethrough,
            baseFontProps.superscript,
            baseFontProps.subscript
          ),
        });
      }
    }

    // 遍历段落子节点
    for (let i = 0; i < paragraphEl.childNodes.length; i++) {
      const child = paragraphEl.childNodes[i];
      if (!child.localName) continue;

      if (child.localName === "r" && child.namespaceURI === NS_W) {
        processRunElement(child);
      } else if (
        (child.localName === "oMath" || child.localName === "oMathPara") &&
        child.namespaceURI === NS_M
      ) {
        processMathElement(child);
      } else if (child.localName === "hyperlink") {
        // 超链接内也包含 w:r
        const innerRuns = child.getElementsByTagNameNS(NS_W, "r");
        for (let j = 0; j < innerRuns.length; j++) {
          processRunElement(innerRuns[j]);
        }
      }
    }

    // 合并相邻相同格式的 runs
    if (runs.length > 1) {
      const merged = [runs[0]];
      for (let i = 1; i < runs.length; i++) {
        const prev = merged[merged.length - 1];
        const curr = runs[i];
        if (
          JSON.stringify(prev.rStyle) === JSON.stringify(curr.rStyle) &&
          prev.isFormula === curr.isFormula &&
          prev.formulaFormat === curr.formulaFormat
        ) {
          prev.text += curr.text;
        } else {
          merged.push(curr);
        }
      }
      const inheritedFont =
        inheritedProps.fontAscii ||
        inheritedProps.fontHAnsi ||
        inheritedProps.fontEastAsia ||
        inheritedProps.fontCs ||
        "";
      return merged.length > 0 ? ensureRunsHaveFontName(merged, inheritedFont) : null;
    }

    const inheritedFont =
      inheritedProps.fontAscii ||
      inheritedProps.fontHAnsi ||
      inheritedProps.fontEastAsia ||
      inheritedProps.fontCs ||
      "";
    return runs.length > 0 ? ensureRunsHaveFontName(runs, inheritedFont) : null;
  } catch (e) {
    return null;
  }
}

async function readTableRowDimensions(context, table) {
  const heights = table.rows.items.map(row => {
    const height = Number(row.preferredHeight);
    return Number.isFinite(height) && height >= 0 && height < 9999999 ? height : 0;
  });
  const rules = heights.map(height => height > 0 ? 1 : 0);
  // preferredHeight alone cannot distinguish a minimum height from an exact
  // height. Preserve the rule from OOXML, including auto rows, when available.
  try {
    const xml = table.getRange('Whole').getOoxml();
    await context.sync();
    const document = new DOMParser().parseFromString(xml.value, 'application/xml');
    const namespace = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
    const tableNode = document.getElementsByTagNameNS(namespace, 'tbl')[0];
    const rows = Array.from(tableNode.children).filter(node => node.localName === 'tr');
    rows.forEach((row, index) => {
      if (index >= heights.length) return;
      const properties = Array.from(row.children).find(node => node.localName === 'trPr');
      const height = properties && Array.from(properties.children).find(node => node.localName === 'trHeight');
      if (!height) return;
      const value = Number(height.getAttributeNS(namespace, 'val')) / 20;
      if (Number.isFinite(value) && value >= 0) heights[index] = value;
      const rule = height.getAttributeNS(namespace, 'hRule');
      rules[index] = rule === 'exact' ? 2 : rule === 'auto' ? 0 : 1;
    });
  } catch (error) {
    // Older hosts still expose preferredHeight; the minimum-height semantics
    // of that API are retained when OOXML is unavailable.
  }
  return heights.some(height => height > 0) ? { rowHeights: heights, rowHeightRules: rules } : {};
}

// ============== 解析函数 ==============

/**
 * 解析 Word 文档内容为 JSON（异步，基于 Office.js API）
 *
 * @param {string} scope - 'selection' 解析选区, 'body' 解析全文
 * @param {number} [startParaIndex] - 可选，起始全文段落索引（0-based），
 *   传入后走快速路径：O(1) 定位仅解析指定范围段落，忽略 scope 参数
 * @param {number} [endParaIndex] - 可选，结束全文段落索引（0-based，含），
 *   省略时默认等于 startParaIndex（即只解析单段）；-1 表示解析到文档末尾
 * @returns {Promise<Object>} - JSON 数据或错误对象
 */
async function parseDocxToJSON(scope = "selection", startParaIndex, endParaIndex) {
  const includeUnderlineColor = supportsRequirementSet("WordApiDesktop", "1.3");
  const fontReadProperties = getFontReadProperties(includeUnderlineColor);
  try {
    return await Word.run(async (context) => {
      await ensureAllParagraphsHaveHiddenBookmarks(context);
      let documentFallbackFontName = DEFAULT_FALLBACK_FONT_NAME;
      try {
        const bodyFont = context.document.body.font;
        bodyFont.load("name");
        await context.sync();
        const bodyFontName = String(bodyFont.name || "").trim();
        if (bodyFontName) {
          documentFallbackFontName = bodyFontName;
        }
      } catch (e) {}
      // ========== 快速路径：按 paraIndex 范围解析 ==========
      if (startParaIndex !== undefined && startParaIndex !== null) {
        // endParaIndex 省略时默认等于 startParaIndex（单段）
        if (endParaIndex === undefined || endParaIndex === null) {
          endParaIndex = startParaIndex;
        }

        const allParas = context.document.body.paragraphs;
        allParas.load("items/uniqueLocalId");
        await context.sync();

        // endParaIndex === -1 表示解析到文档末尾
        if (endParaIndex === -1) {
          endParaIndex = allParas.items.length - 1;
        }

        // 超过文档总段落数时，自动截断到最后一个段落
        if (endParaIndex >= allParas.items.length) {
          endParaIndex = allParas.items.length - 1;
        }

        if (startParaIndex < 0 || startParaIndex >= allParas.items.length) {
          return {
            error: `startParaIndex ${startParaIndex} 超出范围，文档共 ${allParas.items.length} 段`,
          };
        }
        if (endParaIndex < startParaIndex) {
          return {
            error: `endParaIndex ${endParaIndex} 无效（startParaIndex=${startParaIndex}，文档共 ${allParas.items.length} 段）`,
          };
        }

        // 批量 load 范围内所有段落（完整属性）
        for (let idx = startParaIndex; idx <= endParaIndex; idx++) {
          allParas.items[idx].load(
            "text,alignment,lineSpacing,firstLineIndent,leftIndent,rightIndent,spaceBefore,spaceAfter,style,isListItem,tableNestingLevel,lineUnitBefore,lineUnitAfter,outlineLevel,uniqueLocalId"
          );
        }
        // 范围外段落只需加载 tableNestingLevel（用于全文表格映射）
        for (let idx = 0; idx < allParas.items.length; idx++) {
          if (idx < startParaIndex || idx > endParaIndex) {
            allParas.items[idx].load("tableNestingLevel");
          }
        }
        await context.sync();

        const rangeResult = { paragraphs: [], tables: [] };
        // 强制为全文段落补齐隐藏书签，确保每段都具备 paraID
        const allParaIDs = await resolveParagraphParaIDs(context, allParas.items);
        const paragraphPageRanges = await loadParagraphPageRanges(
          context,
          allParas.items.slice(startParaIndex, endParaIndex + 1)
        );
        const getRangeParaIDByDocIndex = (docIndex) => {
          if (docIndex < 0 || docIndex >= allParaIDs.length) {
            throw new Error(`段落索引 ${docIndex} 超出已解析 paraID 范围`);
          }
          return allParaIDs[docIndex];
        };

        // 检测范围内的表格段落范围（连续 tableNestingLevel > 0 的段落组）
        const tableParagraphRanges = [];
        {
          let currentTableRange = null;
          for (let idx = startParaIndex; idx <= endParaIndex; idx++) {
            if (allParas.items[idx].tableNestingLevel > 0) {
              if (!currentTableRange) {
                currentTableRange = { start: idx, end: idx };
              } else {
                currentTableRange.end = idx;
              }
            } else {
              if (currentTableRange) {
                tableParagraphRanges.push(currentTableRange);
                currentTableRange = null;
              }
            }
          }
          if (currentTableRange) tableParagraphRanges.push(currentTableRange);
        }

        // 如果范围内包含表格，加载 body.tables 并解析
        if (tableParagraphRanges.length > 0) {
          // 确定全文所有表格段落范围，用于与 body.tables 建立顺序对应
          const allTableParaRanges = [];
          {
            let cur = null;
            for (let i = 0; i < allParas.items.length; i++) {
              if (allParas.items[i].tableNestingLevel > 0) {
                if (!cur) {
                  cur = { start: i, end: i };
                } else {
                  cur.end = i;
                }
              } else {
                if (cur) {
                  allTableParaRanges.push(cur);
                  cur = null;
                }
              }
            }
            if (cur) allTableParaRanges.push(cur);
          }

          const bodyTables = context.document.body.tables;
          bodyTables.load("items");
          await context.sync();

          // 解析范围内命中的表格
          for (const tpr of tableParagraphRanges) {
            // 找到此表格段落范围对应的 body.tables 索引
            const tableIdx = allTableParaRanges.findIndex(
              (r) => r.start === tpr.start && r.end === tpr.end
            );
            if (tableIdx < 0 || tableIdx >= bodyTables.items.length) continue;

            const table = bodyTables.items[tableIdx];
            table.load("rowCount,values,alignment");
            table.rows.load("items");
            await context.sync();

            const tableData = {
              rows: table.rowCount,
              columns: 0,
              cells: [],
              tStyle: [getAlignmentName(table.alignment)],
              paraIndex: tpr.start,
              paraID: getRangeParaIDByDocIndex(tpr.start),
              endParaIndex: tpr.end,
              endParaID: getRangeParaIDByDocIndex(tpr.end),
            };

            const tableRows = table.rows;

            // Load before reading Office.js properties.
            for (const row of tableRows.items) {
              row.load("cellCount,preferredHeight");
              row.cells.load("items");
            }
            await context.sync();
            Object.assign(tableData, await readTableRowDimensions(context, table));
            const tablePages = await loadParagraphPageRanges(context, [table], "Whole");
            Object.assign(tableData, tablePages.get(table) || {});

            // 加载单元格属性
            for (const row of tableRows.items) {
              for (const cell of row.cells.items) {
                cell.load("columnWidth,rowIndex,cellIndex,verticalAlignment,width");
                cell.body.load("text");
                cell.body.paragraphs.load("items");
              }
            }
            await context.sync();

            // 捕获列宽
            try {
              const firstRow = tableRows.items[0];
              if (firstRow && firstRow.cells.items.length > 0) {
                const columnWidths = firstRow.cells.items.map((c) => c.columnWidth || c.width || 0);
                if (columnWidths.some((w) => w > 0)) {
                  tableData.columnWidths = columnWidths;
                }
              }
            } catch (e) {}

            // 加载段落详情
            for (const row of tableRows.items) {
              for (const cell of row.cells.items) {
                for (const para of cell.body.paragraphs.items) {
                  para.load(
                    "text,alignment,lineSpacing,firstLineIndent,leftIndent,rightIndent,spaceBefore,spaceAfter"
                  );
                }
              }
            }
            await context.sync();

            // 解析单元格
            let tableParaCursor = tpr.start;
            for (const row of tableRows.items) {
              const rowData = [];
              if (row.cells.items.length > tableData.columns) {
                tableData.columns = row.cells.items.length;
              }

              for (const cell of row.cells.items) {
                const cellParas = cell.body.paragraphs;

                const paragraphsData = [];
                for (const para of cellParas.items) {
                  const paraText = cleanText(para.text || "");
                  const cellParaIndex = tableParaCursor++;
                  const cellParaID = cellParaIndex <= tpr.end
                    ? getRangeParaIDByDocIndex(cellParaIndex)
                    : null;

                  const cellRuns = [];
                  if (paraText) {
                    const inlineRanges = para.getTextRanges(["\t", "\n"], true);
                    inlineRanges.load("items");
                    await context.sync();

                    for (const ir of inlineRanges.items) {
                      ir.load("text");
                      ir.font.load(
                        "name,size,bold,italic,underline,color,highlightColor,strikeThrough,superscript,subscript"
                      );
                    }
                    await context.sync();

                    let lastFmtKey = null;
                    let curRun = null;
                    for (const ir of inlineRanges.items) {
                      const t = ir.text || "";
                      if (!t || t.match(/^[\r\n\u0007]$/)) continue;
                      const font = ir.font;
                      const fmtKey = `${font.name}_${font.size}_${font.bold}_${font.italic}_${font.color}_${font.highlightColor}`;
                      if (fmtKey === lastFmtKey && curRun) {
                        curRun.text += t;
                      } else {
                        if (curRun && curRun.text) {
                          const normalizedRun = normalizeParsedRun(curRun);
                          if (normalizedRun && normalizedRun.text) {
                            cellRuns.push(normalizedRun);
                          }
                        }
                        curRun = {
                          text: t,
                          rStyle: makeRStyle(
                            font.name || "",
                            font.size || 12,
                            font.bold === true,
                            font.italic === true,
                            getUnderlineValue(font.underline),
                            "#000000",
                            font.color || "#000000",
                            getHighlightValue(font.highlightColor),
                            font.strikeThrough === true,
                            font.superscript === true,
                            font.subscript === true
                          ),
                        };
                        lastFmtKey = fmtKey;
                      }
                    }
                    if (curRun && curRun.text) {
                      const normalizedRun = normalizeParsedRun(curRun);
                      if (normalizedRun && normalizedRun.text) {
                        cellRuns.push(normalizedRun);
                      }
                    }
                  }

                  ensureRunsHaveFontName(cellRuns, documentFallbackFontName);
                  paragraphsData.push({
                    pStyle: makePStyle(
                      getAlignmentName(para.alignment),
                      para.lineSpacing || 0,
                      para.leftIndent || 0,
                      para.rightIndent || 0,
                      para.firstLineIndent || 0,
                      para.spaceBefore || 0,
                      para.spaceAfter || 0,
                      ""
                    ),
                    runs: cellRuns,
                    paraIndex: cellParaIndex,
                    paraID: cellParaID,
                  });
                }

                rowData.push({
                  paragraphs: paragraphsData.length > 0 ? paragraphsData : undefined,
                  cStyle: makeCStyle(
                    1,
                    1,
                    getAlignmentName(
                      cellParas.items.length > 0 ? cellParas.items[0].alignment : "Left"
                    ),
                    getVerticalAlignmentName(cell.verticalAlignment)
                  ),
                });
              }
              tableData.cells.push(rowData);
            }

            rangeResult.tables.push(tableData);
          }
        }

        for (let idx = startParaIndex; idx <= endParaIndex; idx++) {
          const para = allParas.items[idx];
          const paraID = getRangeParaIDByDocIndex(idx);

          // 表格内段落
          if (para.tableNestingLevel > 0) {
            rangeResult.paragraphs.push({
              pStyle: readParagraphPStyle(para),
              runs: [],
              paraIndex: idx,
              paraID: paraID,
              inTable: true,
            });
            continue;
          }

          const paraText = cleanText(para.text || "");
          const isBlankText = !paraText || paraText.match(/^[\r\n\f\u0007]*$/);

          if (isBlankText) {
            const picRuns = [];
            await appendParagraphInlinePictureRuns(picRuns, para, context);
            if (picRuns.length === 0) {
              rangeResult.paragraphs.push({
                pStyle: readParagraphPStyle(para),
                runs: [],
                paraIndex: idx,
                paraID: paraID,
                ...(paragraphPageRanges.get(para) || {}),
              });
            } else {
              rangeResult.paragraphs.push({
                pStyle: readParagraphPStyle(para),
                runs: picRuns,
                paraIndex: idx,
                paraID: paraID,
                ...(paragraphPageRanges.get(para) || {}),
              });
            }
            continue;
          }

          let styleName = "";
          try {
            styleName = para.style || "";
          } catch (e) {}

          // 解析 runs（OOXML 优先）
          let runs = null;
          try {
            const ooxmlResult = para.getOoxml();
            await context.sync();
            runs = parseRunsFromOoxml(ooxmlResult.value);
          } catch (e) {}

          if (!runs) {
            runs = [];
            const inlineRanges = para.getTextRanges(["\t", "\n"], true);
            inlineRanges.load("items");
            await context.sync();
            for (const ir of inlineRanges.items) {
              ir.load("text");
              ir.font.load(fontReadProperties);
            }
            await context.sync();
            let lastFormatKey = null;
            let currentRun = null;
            for (const ir of inlineRanges.items) {
              const t = ir.text || "";
              if (!t || t.match(/^[\r\n\f\u0007]+$/)) continue;
              const font = ir.font;
              const formatKey = [
                font.name,
                font.size,
                font.bold,
                font.italic,
                font.underline,
                font.color,
                font.highlightColor,
                font.strikeThrough,
                font.superscript,
                font.subscript,
              ].join("|");
              if (formatKey === lastFormatKey && currentRun) {
                currentRun.text += t;
              } else {
                if (currentRun && currentRun.text) {
                  const normalizedRun = normalizeParsedRun(currentRun);
                  if (normalizedRun && normalizedRun.text) {
                    runs.push(normalizedRun);
                  }
                }
                currentRun = {
                  text: t,
                  rStyle: makeRStyle(
                    font.name || "",
                    font.size || 12,
                    font.bold === true,
                    font.italic === true,
                    getUnderlineValue(font.underline),
                    getLoadedUnderlineColor(font, includeUnderlineColor),
                    font.color || "#000000",
                    getHighlightValue(font.highlightColor),
                    font.strikeThrough === true,
                    font.superscript === true,
                    font.subscript === true
                  ),
                };
                lastFormatKey = formatKey;
              }
            }
            if (currentRun && currentRun.text) {
              const normalizedRun = normalizeParsedRun(currentRun);
              if (normalizedRun && normalizedRun.text) {
                runs.push(normalizedRun);
              }
            }
          }

          if (!runs || runs.length === 0) {
            runs = [];
          }

          await appendParagraphInlinePictureRuns(runs, para, context);
          ensureRunsHaveFontName(runs, documentFallbackFontName);

          rangeResult.paragraphs.push({
            pStyle: readParagraphPStyle(para),
            runs: runs,
            paraIndex: idx,
            paraID: paraID,
            ...(paragraphPageRanges.get(para) || {}),
          });
        }

        return orderReadDocumentBlocks(deduplicateStyles(rangeResult));
      }

      // ========== 常规路径：解析选区或全文 ==========
      const range = scope === "body" ? context.document.body : context.document.getSelection();

      // 加载段落和表格（核心，不可失败）
      const paragraphs = range.paragraphs;
      paragraphs.load("items/uniqueLocalId");
      const tables = range.tables;
      tables.load("items");
      await context.sync();

      let fields = { items: [] };
      try {
        fields = range.fields;
        fields.load("items");
        await context.sync();
      } catch (e) {
        fields = { items: [] };
      }

      const result = {
        paragraphs: [],
        tables: [],
      };

      // === 解析域代码 ===
      try {
        if (fields.items && fields.items.length > 0) {
          for (const field of fields.items) {
            field.load("code");
          }
          await context.sync();

          for (const field of fields.items) {
            const fieldCode = field.code || "";
            if (fieldCode.toUpperCase().includes("TOC")) {
              result.hasTOC = true;
              result.tocFieldCode = fieldCode.trim();
            }
          }
        }
      } catch (e) {
        // fields API 可能不可用
      }

      // === 收集表格范围用于段落排除 ===
      const tableRangesInfo = [];
      if (tables.items && tables.items.length > 0) {
        for (const table of tables.items) {
          table.load("rowCount,values,alignment");
          table.rows.load("items");
        }
        await context.sync();

        for (const table of tables.items) {
          const tableRows = table.rows;
          for (const row of tableRows.items) {
            row.load("cellCount,preferredHeight");
            row.cells.load("items");
          }
        }
        await context.sync();

        // 解析每个表格
        for (const table of tables.items) {
          const tableData = {
            rows: table.rowCount,
            columns: 0,
            cells: [],
            tStyle: [getAlignmentName(table.alignment)],
          };

          Object.assign(tableData, await readTableRowDimensions(context, table));
          const tablePages = await loadParagraphPageRanges(context, [table], "Whole");
          Object.assign(tableData, tablePages.get(table) || {});

          const tableRows = table.rows;
          for (const row of tableRows.items) {
            for (const cell of row.cells.items) {
              cell.load("columnWidth,rowIndex,cellIndex,verticalAlignment,width");
              cell.body.load("text");
              const cellParas = cell.body.paragraphs;
              cellParas.load("items");
            }
          }
          await context.sync();

          // 加载每个单元格中段落的详细信息
          for (const row of tableRows.items) {
            for (const cell of row.cells.items) {
              const cellParas = cell.body.paragraphs;
              for (const para of cellParas.items) {
                para.load(
                  "text,alignment,lineSpacing,firstLineIndent,leftIndent,rightIndent,spaceBefore,spaceAfter,style,lineUnitBefore,lineUnitAfter"
                );
                const runs = para.getTextRanges([" "], false);
                runs.load("items");
              }
            }
          }
          await context.sync();

          // 捕获列宽（从第一行的单元格获取）
          try {
            const firstRow = tableRows.items[0];
            if (firstRow && firstRow.cells.items.length > 0) {
              const columnWidths = firstRow.cells.items.map((c) => c.columnWidth || c.width || 0);
              if (columnWidths.some((w) => w > 0)) {
                tableData.columnWidths = columnWidths;
              }
            }
          } catch (e) {}

          for (const row of tableRows.items) {
            const rowData = [];
            if (row.cells.items.length > tableData.columns) {
              tableData.columns = row.cells.items.length;
            }

            for (const cell of row.cells.items) {
              const cellText = cleanText(cell.body.text || "");
              const cellParas = cell.body.paragraphs;

              // 解析单元格段落和 runs
              const paragraphsData = [];
              for (const para of cellParas.items) {
                const paraText = cleanText(para.text || "");
                if (!paraText) {
                  paragraphsData.push({
                    pStyle: makePStyle(
                      getAlignmentName(para.alignment),
                      para.lineSpacing || 0,
                      para.leftIndent || 0,
                      para.rightIndent || 0,
                      para.firstLineIndent || 0,
                      para.spaceBefore || 0,
                      para.spaceAfter || 0,
                      ""
                    ),
                    runs: [],
                  });
                  continue;
                }

                // 加载 runs
                const inlineRanges = para.getTextRanges(["\t", "\n"], true);
                inlineRanges.load("items");
                await context.sync();

                for (const ir of inlineRanges.items) {
                  ir.load("text");
                  ir.font.load(
                    "name,size,bold,italic,underline,color,highlightColor,strikeThrough,superscript,subscript"
                  );
                }
                await context.sync();

                const runs = [];
                let lastFormatKey = null;
                let currentRun = null;

                for (const ir of inlineRanges.items) {
                  const t = ir.text || "";
                  if (!t || t.match(/^[\r\n\u0007]$/)) continue;

                  const font = ir.font;
                  const formatKey = `${font.name}_${font.size}_${font.bold}_${font.italic}_${font.color}_${font.highlightColor}`;

                  if (formatKey === lastFormatKey && currentRun) {
                    currentRun.text += t;
                  } else {
                    if (currentRun && currentRun.text) {
                      const normalizedRun = normalizeParsedRun(currentRun);
                      if (normalizedRun && normalizedRun.text) {
                        runs.push(normalizedRun);
                      }
                    }
                    currentRun = {
                      text: t,
                      rStyle: makeRStyle(
                        font.name || "",
                        font.size || 12,
                        font.bold === true,
                        font.italic === true,
                        getUnderlineValue(font.underline),
                        "#000000",
                        font.color || "#000000",
                        getHighlightValue(font.highlightColor),
                        font.strikeThrough === true,
                        font.superscript === true,
                        font.subscript === true
                      ),
                    };
                    lastFormatKey = formatKey;
                  }
                }
                if (currentRun && currentRun.text) {
                  const normalizedRun = normalizeParsedRun(currentRun);
                  if (normalizedRun && normalizedRun.text) {
                    runs.push(normalizedRun);
                  }
                }

                ensureRunsHaveFontName(runs, documentFallbackFontName);
                if (runs.length > 0) {
                  paragraphsData.push({
                    text: paraText,
                    pStyle: makePStyle(
                      getAlignmentName(para.alignment),
                      para.lineSpacing || 0,
                      para.leftIndent || 0,
                      para.rightIndent || 0,
                      para.firstLineIndent || 0,
                      para.spaceBefore || 0,
                      para.spaceAfter || 0,
                      ""
                    ),
                    runs: runs,
                  });
                }
              }

              // 获取单元格级别字体信息作为 rStyle（取第一个段落的字体）
              let cellRStyle = undefined;
              try {
                if (cellParas.items.length > 0) {
                  const firstPara = cellParas.items[0];
                  const pFont = firstPara.font;
                  pFont.load(
                    "name,size,bold,italic,underline,color,highlightColor,strikeThrough,superscript,subscript"
                  );
                  await context.sync();
                  cellRStyle = makeRStyle(
                    pFont.name || "",
                    pFont.size || 12,
                    pFont.bold === true,
                    pFont.italic === true,
                    getUnderlineValue(pFont.underline),
                    "#000000",
                    pFont.color || "#000000",
                    getHighlightValue(pFont.highlightColor),
                    pFont.strikeThrough === true,
                    pFont.superscript === true,
                    pFont.subscript === true
                  );
                }
              } catch (e) {}

              rowData.push({
                text: cellText,
                paragraphs: paragraphsData.length > 0 ? paragraphsData : undefined,
                rStyle: cellRStyle,
                cStyle: makeCStyle(
                  1,
                  1,
                  getAlignmentName(
                    cellParas.items.length > 0 ? cellParas.items[0].alignment : "Left"
                  ),
                  getVerticalAlignmentName(cell.verticalAlignment)
                ),
              });
            }
            tableData.cells.push(rowData);
          }

          result.tables.push(tableData);
          tableRangesInfo.push(table);
        }
      }

      // === 解析段落 ===
      // 始终从 body.paragraphs 获取段落，数组下标即全文索引
      const bodyParas = context.document.body.paragraphs;
      bodyParas.load("items/uniqueLocalId");
      await context.sync();

      if (bodyParas.items && bodyParas.items.length > 0) {
        // 选区模式：确定哪些 body 段落在选区内
        let inSelectionSet = null; // null 表示全选（body 模式）
        if (scope !== "body") {
          const selRange = context.document.getSelection();
          const comparisons = bodyParas.items.map((bp) =>
            bp.getRange("Whole").compareLocationWith(selRange)
          );
          await context.sync();
          inSelectionSet = new Set();
          for (let i = 0; i < comparisons.length; i++) {
            const v = comparisons[i].value;
            // Inside / Equal / InsideStart / InsideEnd = 段落落在选区内
            if (v === "Inside" || v === "Equal" || v === "InsideStart" || v === "InsideEnd") {
              inSelectionSet.add(i);
            }
          }
        }

        for (const para of bodyParas.items) {
          para.load(
            "text,alignment,lineSpacing,firstLineIndent,leftIndent,rightIndent,spaceBefore,spaceAfter,style,isListItem,tableNestingLevel,lineUnitBefore,lineUnitAfter,outlineLevel,uniqueLocalId"
          );
        }
        await context.sync();

        // 额外加载 listItem、font、range 等调试属性
        for (const para of bodyParas.items) {
          try {
            if (para.isListItem) {
              para.listItem.load("level,listString,siblingIndex");
            }
          } catch (e) {}
          try {
            para.font.load("name,size,bold,italic,underline,color,highlightColor");
          } catch (e) {}
        }
        try {
          await context.sync();
        } catch (e) {}

        const paragraphPageRanges = await loadParagraphPageRanges(context, bodyParas.items);
        const bodyParaIDs = await resolveParagraphParaIDs(context, bodyParas.items);

        // === 计算表格 paraIndex / endParaIndex ===
        // 通过 tableNestingLevel 找到连续的表格段落范围，按顺序映射到 result.tables
        if (result.tables.length > 0) {
          const tableParagraphRanges = [];
          let currentTableRange = null;
          for (let i = 0; i < bodyParas.items.length; i++) {
            if (bodyParas.items[i].tableNestingLevel > 0) {
              if (!currentTableRange) {
                currentTableRange = { start: i, end: i };
              } else {
                currentTableRange.end = i;
              }
            } else {
              if (currentTableRange) {
                tableParagraphRanges.push(currentTableRange);
                currentTableRange = null;
              }
            }
          }
          if (currentTableRange) tableParagraphRanges.push(currentTableRange);

          for (let ti = 0; ti < result.tables.length && ti < tableParagraphRanges.length; ti++) {
            const tableStart = tableParagraphRanges[ti].start;
            const tableEnd = tableParagraphRanges[ti].end;
            result.tables[ti].paraIndex = tableStart;
            result.tables[ti].paraID = bodyParaIDs[tableStart];
            result.tables[ti].endParaIndex = tableEnd;
            result.tables[ti].endParaID = bodyParaIDs[tableEnd];
            annotateTableCellParagraphs(result.tables[ti], bodyParaIDs);
          }
        }

        for (let _paraIdx = 0; _paraIdx < bodyParas.items.length; _paraIdx++) {
          // 选区模式：跳过不在选区内的段落
          if (inSelectionSet && !inSelectionSet.has(_paraIdx)) continue;

          const para = bodyParas.items[_paraIdx];

          // 跳过表格内段落
          if (para.tableNestingLevel > 0) continue;

          const paraText = cleanText(para.text || "");
          const isBlankText = !paraText || paraText.match(/^[\r\n\f\u0007]*$/);

          const paraID = bodyParaIDs[_paraIdx];
          if (isBlankText) {
            const picRuns = [];
            await appendParagraphInlinePictureRuns(picRuns, para, context);
            if (picRuns.length === 0) {
              result.paragraphs.push({
                pStyle: readParagraphPStyle(para),
                runs: [],
                paraIndex: _paraIdx,
                paraID: paraID,
                ...(paragraphPageRanges.get(para) || {}),
              });
            } else {
              result.paragraphs.push({
                pStyle: readParagraphPStyle(para),
                runs: picRuns,
                paraIndex: _paraIdx,
                paraID: paraID,
                ...(paragraphPageRanges.get(para) || {}),
              });
            }
            continue;
          }

          let styleName = "";
          try {
            styleName = para.style || "";
          } catch (e) {}

          // === 优先使用 OOXML 解析 runs（精确获取 Word 内部 run 边界）===
          let runs = null;
          try {
            const ooxmlResult = para.getOoxml();
            await context.sync();
            const ooxmlRuns = parseRunsFromOoxml(ooxmlResult.value);
            if (ooxmlRuns && ooxmlRuns.length > 0) {
              runs = ooxmlRuns;

              // 如果仍有 run 字体为空，用 Office.js API 按字符偏移获取实际字体
              const hasEmptyFont = runs.some((r) => !r.rStyle[RSTYLE.FONT_NAME]);
              if (hasEmptyFont) {
                try {
                  // 获取段落中每个 run 对应的文本范围及其字体
                  const paraRange = para.getRange("Whole");
                  // 用每个 run 的文本去 search 定位
                  let charOffset = 0;
                  for (const run of runs) {
                    if (run.rStyle[RSTYLE.FONT_NAME]) {
                      charOffset += run.text.length;
                      continue;
                    }
                    // 尝试通过 search 找到文本并读取字体
                    try {
                      const searchResults = para.search(run.text, {
                        matchCase: true,
                        matchWholeWord: false,
                      });
                      searchResults.load("items");
                      await context.sync();
                      if (searchResults.items.length > 0) {
                        const matchItem = searchResults.items[0];
                        matchItem.font.load("name");
                        await context.sync();
                        if (matchItem.font.name) {
                          run.rStyle[RSTYLE.FONT_NAME] = matchItem.font.name;
                        }
                      }
                    } catch (searchErr) {
                      // search 失败，尝试用段落级字体
                    }
                    charOffset += run.text.length;
                  }

                  // 仍然有空字体的 run，最后用段落级字体兜底
                  const stillEmpty = runs.filter((r) => !r.rStyle[RSTYLE.FONT_NAME]);
                  if (stillEmpty.length > 0) {
                    const paraFont = para.font;
                    paraFont.load("name");
                    await context.sync();
                    if (paraFont.name) {
                      for (const run of stillEmpty) {
                        run.rStyle[RSTYLE.FONT_NAME] = paraFont.name;
                      }
                    }
                  }
                } catch (fontFallbackErr) {}
              }
            }
          } catch (e) {}

          // === 降级方案：使用 getTextRanges 拆分 ===
          if (!runs) {
            runs = [];
            const inlineRanges = para.getTextRanges(["\t", "\n"], true);
            inlineRanges.load("items");
            await context.sync();

            for (const ir of inlineRanges.items) {
              ir.load("text");
              ir.font.load(fontReadProperties);
            }
            await context.sync();

            let lastFormatKey = null;
            let currentRun = null;

            for (const ir of inlineRanges.items) {
              const t = ir.text || "";
              if (!t || t.match(/^[\r\n\f\u0007]+$/)) continue;

              const font = ir.font;
              const formatKey = [
                font.name,
                font.size,
                font.bold,
                font.italic,
                font.underline,
                font.color,
                font.highlightColor,
                font.strikeThrough,
                font.superscript,
                font.subscript,
              ].join("|");

              if (formatKey === lastFormatKey && currentRun) {
                currentRun.text += t;
              } else {
                if (currentRun && currentRun.text) {
                  const normalizedRun = normalizeParsedRun(currentRun);
                  if (normalizedRun && normalizedRun.text) {
                    runs.push(normalizedRun);
                  }
                }
                currentRun = {
                  text: t,
                  rStyle: makeRStyle(
                    font.name || "",
                    font.size || 12,
                    font.bold === true,
                    font.italic === true,
                    getUnderlineValue(font.underline),
                    getLoadedUnderlineColor(font, includeUnderlineColor),
                    font.color || "#000000",
                    getHighlightValue(font.highlightColor),
                    font.strikeThrough === true,
                    font.superscript === true,
                    font.subscript === true
                  ),
                };
                lastFormatKey = formatKey;
              }
            }
            if (currentRun && currentRun.text) {
              const normalizedRun = normalizeParsedRun(currentRun);
              if (normalizedRun && normalizedRun.text) {
                runs.push(normalizedRun);
              }
            }

            // 最终降级：整段作为一个 run
            if (runs.length === 0 && paraText) {
              const font = para.getRange().font;
              font.load(fontReadProperties);
              await context.sync();

              const fallbackRun = normalizeParsedRun({
                text: paraText,
                rStyle: makeRStyle(
                  font.name || "",
                  font.size || 12,
                  font.bold === true,
                  font.italic === true,
                  getUnderlineValue(font.underline),
                  getLoadedUnderlineColor(font, includeUnderlineColor),
                  font.color || "#000000",
                  getHighlightValue(font.highlightColor),
                  font.strikeThrough === true,
                  font.superscript === true,
                  font.subscript === true
                ),
              });
              if (fallbackRun && fallbackRun.text) {
                runs.push(fallbackRun);
              }
            }
          }

          if (!runs) {
            runs = [];
          }
          await appendParagraphInlinePictureRuns(runs, para, context);
          ensureRunsHaveFontName(runs, documentFallbackFontName);

          const paragraphData = {
            pStyle: readParagraphPStyle(para),
            runs: runs,
            paraIndex: _paraIdx,
            paraID: paraID,
            ...(paragraphPageRanges.get(para) || {}),
          };

          if (paragraphData.runs.length > 0) {
            result.paragraphs.push(paragraphData);
          }
        }
      }

      return orderReadDocumentBlocks(deduplicateStyles(result));
    });
  } catch (error) {
    return { error: "解析失败: " + error.message };
  }
}

/**
 * Read only paragraph text and stable paraIDs. This is used for large-document
 * discovery where character, paragraph, and table style details are unnecessary.
 */
async function parseDocxToJSONLightweight(startParaIndex = 0, endParaIndex = -1) {
  try {
    return await Word.run(async (context) => {
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load("items/text");
      await context.sync();

      const total = paragraphs.items.length;
      const start = Number.isInteger(startParaIndex) ? startParaIndex : 0;
      const end = endParaIndex === -1
        ? total - 1
        : (Number.isInteger(endParaIndex) ? endParaIndex : start);
      if (start < 0 || end < start || end >= total) {
        return {
          error: `轻量读取范围无效：startParaIndex=${startParaIndex}, endParaIndex=${endParaIndex}`,
        };
      }

      const paraIDs = await resolveParagraphParaIDs(context, paragraphs.items);
      const result = { paragraphs: [], _lightweight: true };
      for (let index = start; index <= end; index++) {
        const text = cleanText(paragraphs.items[index]?.text || "");
        result.paragraphs.push({
          runs: text ? [{ text, rStyle: "" }] : [],
          paraIndex: index,
          paraID: paraIDs[index] ?? null,
        });
      }
      return result;
    });
  } catch (error) {
    return { error: "轻量解析失败: " + (error?.message || String(error)) };
  }
}

// ============== 生成函数 ==============

function expandOrderedDocumentBlocks(blocks) {
  const elements = [];
  for (const block of Array.isArray(blocks) ? blocks : []) {
    if (block && Array.isArray(block.tables)) {
      for (const table of block.tables) {
        elements.push({ type: "table", data: table });
      }
    } else {
      elements.push({ type: "paragraph", data: block });
    }
  }
  return elements;
}

function annotateTableCellParagraphs(table, paraIDs) {
  let paraIndex = Number.isInteger(table?.paraIndex) ? table.paraIndex : null;
  const endParaIndex = Number.isInteger(table?.endParaIndex) ? table.endParaIndex : null;
  if (paraIndex === null) {
    return table;
  }

  for (const row of Array.isArray(table.cells) ? table.cells : []) {
    for (const cell of Array.isArray(row) ? row : []) {
      for (const paragraph of Array.isArray(cell?.paragraphs) ? cell.paragraphs : []) {
        if (endParaIndex !== null && paraIndex > endParaIndex) {
          return table;
        }
        paragraph.paraIndex = paraIndex;
        paragraph.paraID = paraIDs?.[paraIndex] ?? null;
        paraIndex += 1;
      }
    }
  }
  return table;
}

function stripRedundantReadTableTextFields(documentJson) {
  for (const block of Array.isArray(documentJson?.paragraphs) ? documentJson.paragraphs : []) {
    if (!Array.isArray(block?.tables)) {
      continue;
    }
    for (const table of block.tables) {
      for (const row of Array.isArray(table?.cells) ? table.cells : []) {
        for (const cell of Array.isArray(row) ? row : []) {
          if (!cell || !Array.isArray(cell.paragraphs) || cell.paragraphs.length === 0) {
            continue;
          }
          for (const paragraph of cell.paragraphs) {
            if (!paragraph || typeof paragraph !== "object") {
              continue;
            }
            const fallbackText = cleanCellText(String(paragraph.text || ""));
            if (
              fallbackText &&
              (!Array.isArray(paragraph.runs) || !paragraph.runs.some((run) => run?.text))
            ) {
              paragraph.runs = [{
                text: fallbackText,
                rStyle: paragraph.rStyle || cell.rStyle || null,
              }];
            }
            delete paragraph.text;
            delete paragraph.rStyle;
          }
          delete cell.text;
          delete cell.rStyle;
        }
      }
    }
  }
  return documentJson;
}

/**
 * Convert read_document's legacy paragraphs/tables shape into the single
 * ordered paragraphs stream used by generate_document.
 */
function orderReadDocumentBlocks(documentJson) {
  if (!documentJson || typeof documentJson !== "object") {
    return documentJson;
  }

  const paragraphs = Array.isArray(documentJson.paragraphs) ? documentJson.paragraphs : [];
  const tables = Array.isArray(documentJson.tables) ? documentJson.tables : [];
  if (tables.length === 0) {
    const result = { ...documentJson, paragraphs };
    delete result.tables;
    return stripRedundantReadTableTextFields(result);
  }

  const tableRanges = tables
    .map((table) => {
      const start = Number.isInteger(table?.paraIndex) ? table.paraIndex : null;
      const end = start !== null && Number.isInteger(table?.endParaIndex)
        && table.endParaIndex >= start
        ? table.endParaIndex
        : start;
      return start === null ? null : { start, end };
    })
    .filter(Boolean);

  const positioned = [];
  const unpositioned = [];
  let sequence = 0;

  for (const paragraph of paragraphs) {
    if (!paragraph || typeof paragraph !== "object" || Array.isArray(paragraph.tables)) {
      if (paragraph && typeof paragraph === "object") {
        unpositioned.push({ sequence: sequence++, block: paragraph });
      }
      continue;
    }
    const paraIndex = Number.isInteger(paragraph.paraIndex) ? paragraph.paraIndex : null;
    const belongsToTable = paragraph.inTable === true || (
      paraIndex !== null
      && tableRanges.some(({ start, end }) => paraIndex >= start && paraIndex <= end)
    );
    if (belongsToTable) {
      continue;
    }
    if (paraIndex === null || paraIndex < 0) {
      unpositioned.push({ sequence: sequence++, block: paragraph });
    } else {
      positioned.push({ paraIndex, kindOrder: 1, sequence: sequence++, block: paragraph });
    }
  }

  for (const table of tables) {
    if (!table || typeof table !== "object") {
      continue;
    }
    const paraIndex = Number.isInteger(table.paraIndex) ? table.paraIndex : null;
    const block = { tables: [table] };
    if (paraIndex === null || paraIndex < 0) {
      unpositioned.push({ sequence: sequence++, block });
    } else {
      positioned.push({ paraIndex, kindOrder: 0, sequence: sequence++, block });
    }
  }

  positioned.sort((left, right) => (
    left.paraIndex - right.paraIndex
    || left.kindOrder - right.kindOrder
    || left.sequence - right.sequence
  ));
  unpositioned.sort((left, right) => left.sequence - right.sequence);

  const result = {
    ...documentJson,
    paragraphs: [
      ...positioned.map((item) => item.block),
      ...unpositioned.map((item) => item.block),
    ],
  };
  delete result.tables;
  return stripRedundantReadTableTextFields(result);
}

function applyGeneratedParagraphStyle(paragraph, pStyle) {
  const alignment = pStyle[PSTYLE.ALIGNMENT] || "left";
  const lineSpacing = pStyle[PSTYLE.LINE_SPACING] || 0;
  const indentLeft = pStyle[PSTYLE.INDENT_LEFT] || 0;
  const indentRight = pStyle[PSTYLE.INDENT_RIGHT] || 0;
  const indentFirstLine = pStyle[PSTYLE.INDENT_FIRST_LINE] || 0;
  const spaceBefore = pStyle[PSTYLE.SPACE_BEFORE] || 0;
  const spaceAfter = pStyle[PSTYLE.SPACE_AFTER] || 0;
  const styleName = pStyle[PSTYLE.STYLE_NAME] || "";

  if (styleName) {
    try {
      paragraph.style = styleName;
    } catch (e) {}
  }
  paragraph.alignment = getAlignmentValue(alignment);
  paragraph.leftIndent = indentLeft;
  paragraph.rightIndent = indentRight;
  paragraph.firstLineIndent = indentFirstLine;
  paragraph.spaceBefore = spaceBefore;
  paragraph.spaceAfter = spaceAfter;
  if (lineSpacing) paragraph.lineSpacing = lineSpacing;
}

async function getGenerationCell(context, paragraph) {
  const cell = paragraph.parentTableCellOrNullObject;
  if (!cell) return null;
  cell.load("isNullObject");
  await context.sync();
  return cell.isNullObject ? null : cell;
}

async function outermostGenerationTable(context, cell) {
  let table = cell.parentTable;
  if (!table) throw new Error("无法确认锚点所属表格，尚未插入");
  for (let depth = 0; depth < 32; depth++) {
    const parent = table.parentTableOrNullObject;
    if (!parent) return table;
    parent.load("isNullObject");
    await context.sync();
    if (parent.isNullObject) return table;
    table = parent;
  }
  throw new Error("无法确认外层表格边界，尚未插入");
}

async function verifyGenerationParagraphInCell(context, paragraph, cellBody) {
  const relation = paragraph.getRange("Whole").compareLocationWith(cellBody.getRange("Whole"));
  await context.sync();
  if (["inside", "insidestart", "insideend", "equal"].includes(String(relation.value).toLowerCase())) return;
  // Do not write any text or styles to a paragraph that Word placed outside
  // the intended cell. Best-effort cleanup of the empty inserted paragraph.
  try {
    paragraph.delete();
    await context.sync();
  } catch (error) {}
  throw new Error("Word 未将新段落插入目标单元格，已停止写入；请重新读取文档核对");
}

/**
 * 从 JSON 数据生成 Word 文档（异步，基于 Office.js API）
 *
 * @param {Object} jsonData - JSON 数据
 * @param {string|number} insertParaID - 必填。0 表示文档开头；其他值表示插入到对应 paraID 段落之后
 * @returns {Promise<Object>} - 成功返回 {success: true}，失败返回 {error: string}
 */
async function generateDocxFromJSON(jsonData, insertParaID) {
  let cellInsertionStarted = false;
  try {
    if (!jsonData || !Array.isArray(jsonData.paragraphs)) {
      return { error: "JSON数据格式不正确" };
    }
    if (Array.isArray(jsonData.tables) && jsonData.tables.length > 0) {
      return { error: "顶层 tables 已停用，请将表格块放入 paragraphs 数组的目标位置" };
    }

    const elements = expandOrderedDocumentBlocks(jsonData.paragraphs);
    const insertScope = jsonData.insertScope ?? "after_paragraph";
    if (!["after_paragraph", "after_table"].includes(insertScope)) {
      return { error: "insertScope 必须为 after_paragraph 或 after_table" };
    }
    if (isDocumentStartInsertParaID(insertParaID) && insertScope === "after_table") {
      return { error: "after_table 需要表格内的真实段落 ID，不能使用 insertParaID=0" };
    }
    const containsFormula = (runs) => runs?.some(run => run?.formula != null || run?.formulaError != null);
    if (elements.some(({ type, data }) =>
      type === "paragraph" ? containsFormula(data.runs) :
        data.cells?.some(row => row.some(cell => cell?.paragraphs?.some(para => containsFormula(para.runs))))
    )) {
      return { error: "formula 公式 run 当前只支持 WPS 文字加载项" };
    }

    const normalizedInsertParaID = normalizeParaID(insertParaID);
    if (normalizedInsertParaID === null) {
      return {
        error: "generate_document 缺少必填 insertParaID；文档开头请传 0，其他位置请传真实 paraID",
      };
    }

    const styles = jsonData.styles || {};

    if (!supportsRequirementSet("WordApiDesktop", "1.4") && elements.some(element =>
      element.type === "table" && element.data.rowHeights?.some((height, index) =>
        (element.data.rowHeightRules?.[index] ?? (Array.isArray(height) ? height[1] : 1)) === 2
      )
    )) {
      return { error: "当前 Word 不支持固定行高（需要 WordApiDesktop 1.4）；请升级 Word 或明确使用最小行高规则 1" };
    }

    return await Word.run(async (context) => {
      let targetRange;
      let reuseEmptyParagraph = false;
      let targetCellBody = null;
      let appendToCellEnd = false;
      let nextCellIndex = 0;
      const insertedParaIDs = [];
      // Reloading body.paragraphs invalidates existing paragraph proxies on
      // Word desktop. Collect the IDs from the very same collection as the
      // anchor, before changing the document.
      const allParagraphs = context.document.body.paragraphs;
      let originalIDs;
      let following = null;

      if (isDocumentStartInsertParaID(insertParaID)) {
        const body = context.document.body;
        allParagraphs.load("items/text");
        await context.sync();
        originalIDs = await resolveParagraphParaIDs(context, allParagraphs.items);
        if (allParagraphs.items.length === 1 && allParagraphs.items[0].text === "" && elements[0]?.type === "paragraph") {
          body.inlinePictures.load("items");
          body.tables.load("items");
          await context.sync();
          reuseEmptyParagraph = !body.inlinePictures.items.length && !body.tables.items.length;
        }
        if (!reuseEmptyParagraph) following = followingBookmark(allParagraphs.items, originalIDs, 0);
        targetRange = body;
      } else {
        allParagraphs.load("items/text");
        await context.sync();
        const targetParaIndex = await findParagraphIndexByParaID(
          context,
          allParagraphs.items,
          normalizedInsertParaID
        );

        if (targetParaIndex < 0) {
          const error = `insertParaID ${insertParaID} 未找到，请重新读取/搜索当前文档后再插入`;
          console.warn(`[generateDocxFromJSON] ${error}`);
          return { error };
        } else {
          originalIDs = await resolveParagraphParaIDs(context, allParagraphs.items);
          if (originalIDs[targetParaIndex] !== normalizedInsertParaID) {
            return { error: "段落标识已变更，请重新读取文档后再插入" };
          }
          targetRange = allParagraphs.items[targetParaIndex];
          const cell = await getGenerationCell(context, targetRange);
          if (insertScope === "after_table") {
            if (!cell) return { error: "after_table 需要表格内的段落 ID，尚未插入" };
            const table = await outermostGenerationTable(context, cell);
            const members = table.getRange("Whole").paragraphs;
            members.load("items");
            await context.sync();
            const last = members.items[members.items.length - 1];
            const names = last.getRange("Start").getBookmarks(true, false);
            await context.sync();
            const lastIndex = (names.value || []).map(parseParaIDFromBookmarkName)
              .map(id => originalIDs.indexOf(id)).find(index => index >= targetParaIndex);
            if (lastIndex !== undefined) following = followingBookmark(allParagraphs.items, originalIDs, lastIndex + 1);
            targetRange = table;
          } else if (cell) {
            if (elements.some(element => element.type === "table")) {
              return { error: "表格内生成仅支持段落和图片；如需在表格外生成新表格，请使用 insertScope=after_table，尚未插入" };
            }
            if (elements.some(element => (element.data.runs || []).some(run =>
              typeof run.text === "string" && /[\r\n\f\u0007]/.test(run.text)
            ))) {
              return { error: "表格内生成必须以独立 paragraphs 分段，run.text 不得包含段落或单元格结束符，尚未插入" };
            }
            targetCellBody = cell.body;
            const cellParagraphs = targetCellBody.paragraphs;
            cellParagraphs.load("items");
            await context.sync();
            const cellAnchorIndex = await findParagraphIndexByParaID(context, cellParagraphs.items, normalizedInsertParaID);
            if (cellAnchorIndex < 0) {
              return { error: "无法确认锚点所属的表格单元格，尚未插入" };
            }
            targetRange = cellParagraphs.items[cellAnchorIndex];
            nextCellIndex = cellAnchorIndex + 1;
            appendToCellEnd = nextCellIndex === cellParagraphs.items.length;
          } else if (elements.some(element => element.type === "table")) {
            following = followingBookmark(allParagraphs.items, originalIDs, targetParaIndex + 1);
          }
        }
      }

      const existingParaIDs = new Set(originalIDs);

      // 不压缩空白段落：有序块中的每一项都必须保留其精确位置。
      const processedElements = elements;
      const location = () => targetRange === context.document.body ? Word.InsertLocation.start : Word.InsertLocation.after;
      const insertNewParagraph = async () => {
        if (reuseEmptyParagraph && targetRange === context.document.body) {
          return allParagraphs.items[0];
        }
        if (!targetCellBody) return targetRange.insertParagraph("", location());
        cellInsertionStarted = true;
        const candidate = appendToCellEnd
          ? targetCellBody.insertParagraph("", Word.InsertLocation.end)
          : targetRange.insertParagraph("", Word.InsertLocation.after);
        // On Word desktop the returned proxy can still point to the preceding
        // paragraph. Re-read the cell before writing any content or bookmarks.
        const cellParagraphs = targetCellBody.paragraphs;
        cellParagraphs.load("items/text");
        await context.sync();
        const inserted = cellParagraphs.items[nextCellIndex++];
        if (!inserted && candidate) {
          candidate.load?.("text");
          await context.sync();
          if (candidate.text === "") await verifyGenerationParagraphInCell(context, candidate, targetCellBody);
        }
        if (!inserted || inserted.text) throw new Error("Word 未在目标单元格创建空段落，已停止写入");
        await verifyGenerationParagraphInCell(context, inserted, targetCellBody);
        return inserted;
      };
      const bookmarkInserted = (paragraph, requested) => {
        if (reuseEmptyParagraph && paragraph === allParagraphs.items[0]) return originalIDs[0];
        return assignParagraphBookmarkID(paragraph, existingParaIDs, requested);
      };

      // 插入内容
      for (let i = 0; i < processedElements.length; i++) {
        const element = processedElements[i];

        if (element.type === "paragraph") {
          const para = element.data;
          const pStyle = resolveStyle(styles, para.pStyle, DEFAULT_PSTYLE);

          // 空段落（无 runs）
          if (isEmptyParagraph(para)) {
            const inserted = await insertNewParagraph();
            applyGeneratedParagraphStyle(inserted, pStyle);
            targetRange = inserted;
            const paraID = bookmarkInserted(inserted, para.paraID);
            if (paraID) {
              insertedParaIDs.push(paraID);
            }
            continue;
          }

          const paraRuns = para.runs || [];
          const hasImageRun = paraRuns.some((r) => r && r.text == null && r.url);
          const fullText = paraRuns.map((r) => r.text || "").join("");
          if (!fullText && !hasImageRun) {
            continue;
          }

          const newParagraph = await insertNewParagraph();
          applyGeneratedParagraphStyle(newParagraph, pStyle);
          const paraID = bookmarkInserted(newParagraph, para.paraID);
          if (paraID) {
            insertedParaIDs.push(paraID);
          }

          for (const run of paraRuns) {
            const isImageRun = run && run.text == null && run.url;
            if (isImageRun) {
              const b64 = await loadImageAsBase64ForInsert(run.url);
              if (!b64) {
                continue;
              }
              const endR = newParagraph.getRange(targetCellBody ? "Content" : "End");
              const pic = endR.insertInlinePictureFromBase64(b64, Word.InsertLocation.end);
              await context.sync();
              if (run.width) {
                pic.width = run.width;
              }
              if (run.height) {
                pic.height = run.height;
              }
              await context.sync();
              continue;
            }

            let runText = run.text || "";
            if (!runText) {
              continue;
            }
            const isExplicitLatexRun = run.isFormula === true && run.formulaFormat === "latex";
            if (isExplicitLatexRun) {
              runText = run.text || normalizeFormulaTextToLatex(run.text);
            }
            const endR = newParagraph.getRange(targetCellBody ? "Content" : "End");
            // Style the exact inserted range. Searching by text loses repeated
            // runs and fails for long strings or Word search metacharacters.
            const insertedText = endR.insertText(runText, Word.InsertLocation.end);
            applyRunStyle(insertedText.font, resolveStyle(styles, run.rStyle, DEFAULT_RSTYLE));
          }

          await context.sync();
          targetRange = newParagraph;
        } else if (element.type === "table") {
          const tableData = element.data;
          const rows = Number(tableData.rows);
          const columns = Number(tableData.columns);
          if (!Number.isFinite(rows) || rows < 1 || !Number.isFinite(columns) || columns < 1) {
            console.warn("[generateDocxFromJSON] 跳过无效表格:", tableData);
            continue;
          }
          const tStyle = resolveStyle(styles, tableData.tStyle, ["center"]);

          // 构建表格数据值数组
          const values = [];
          for (let row = 0; row < rows; row++) {
            const rowValues = [];
            if (tableData.cells && tableData.cells[row]) {
              for (let col = 0; col < columns; col++) {
                const cellData = tableData.cells[row][col];
                if (cellData) {
                  let cellText = cellData.text || "";
                  if (!cellText && cellData.paragraphs) {
                    cellText = cellData.paragraphs
                      .map((p) => {
                        if (p.runs) return p.runs.map((r) => r.text || "").join("");
                        return p.text || "";
                      })
                      .join("\n");
                  }
                  rowValues.push(cleanText(cellText));
                } else {
                  rowValues.push("");
                }
              }
            }
            // 补齐列数
            while (rowValues.length < columns) {
              rowValues.push("");
            }
            values.push(rowValues);
          }

          // Word can rebind a temporary paragraph to the first cell after
          // insertTable. Deleting such a paragraph erases the first cell.
          const newTable = targetRange.insertTable(rows, columns, location(), values);

          // 设置表格对齐
          newTable.alignment = getAlignmentValue(tStyle[0] || "center");

          // 应用单元格格式
          newTable.load("rows");
          await context.sync();

          // 设置列宽
          if (tableData.columnWidths && tableData.columnWidths.length === columns) {
            for (let row = 0; row < tableData.cells.length; row++) {
              for (let col = 0; col < columns; col++) {
                if (tableData.columnWidths[col] > 0) {
                  try {
                    const cell = newTable.getCell(row, col);
                    cell.columnWidth = tableData.columnWidths[col];
                  } catch (e) {}
                }
              }
            }
            await context.sync();
          }

          // 设置行高
          if (tableData.rowHeights && tableData.rowHeights.length === rows) {
            const tableRows = newTable.rows;
            tableRows.load("items");
            await context.sync();
            for (let r = 0; r < rows; r++) {
              try {
                const item = tableData.rowHeights[r];
                const height = Array.isArray(item) ? item[0] : item;
                const rule = tableData.rowHeightRules?.[r] ?? (Array.isArray(item) ? item[1] : 1);
                if (supportsRequirementSet("WordApiDesktop", "1.4")) {
                  tableRows.items[r].setHeight(height || 0, ["Auto", "AtLeast", "Exactly"][rule]);
                } else if (height > 0 && rule !== 0) {
                  tableRows.items[r].preferredHeight = height;
                }
              } catch (e) {}
            }
            await context.sync();
          }

          for (let row = 0; row < tableData.cells.length; row++) {
            for (let col = 0; col < tableData.cells[row].length; col++) {
              const cellData = tableData.cells[row][col];
              if (!cellData) continue;

              const cStyle = resolveStyle(styles, cellData.cStyle, DEFAULT_CSTYLE);

              try {
                const cell = newTable.getCell(row, col);
                cell.verticalAlignment = getVerticalAlignmentValue(
                  cStyle[CSTYLE.VERTICAL_ALIGNMENT] || "center"
                );

                // 设置单元格段落格式
                const cellBody = cell.body;
                cellBody.paragraphs.load("items");
                await context.sync();

                if (cellData.paragraphs && cellData.paragraphs.length > 0) {
                  // 有多段落数据时，逐段设置段落格式和 run 字符格式
                  for (
                    let pi = 0;
                    pi < cellData.paragraphs.length && pi < cellBody.paragraphs.items.length;
                    pi++
                  ) {
                    const paraData = cellData.paragraphs[pi];
                    const cellPara = cellBody.paragraphs.items[pi];
                    const pStyle = resolveStyle(styles, paraData.pStyle, DEFAULT_PSTYLE);

                    cellPara.alignment = getAlignmentValue(pStyle[PSTYLE.ALIGNMENT] || "center");
                    if (pStyle[PSTYLE.INDENT_LEFT])
                      cellPara.leftIndent = pStyle[PSTYLE.INDENT_LEFT];
                    if (pStyle[PSTYLE.INDENT_RIGHT])
                      cellPara.rightIndent = pStyle[PSTYLE.INDENT_RIGHT];
                    cellPara.firstLineIndent = pStyle[PSTYLE.INDENT_FIRST_LINE] || 0;
                    if (pStyle[PSTYLE.SPACE_BEFORE])
                      cellPara.spaceBefore = pStyle[PSTYLE.SPACE_BEFORE];
                    if (pStyle[PSTYLE.SPACE_AFTER])
                      cellPara.spaceAfter = pStyle[PSTYLE.SPACE_AFTER];
                    if (pStyle[PSTYLE.LINE_SPACING])
                      cellPara.lineSpacing = pStyle[PSTYLE.LINE_SPACING];

                    // 应用 run 字符格式
                    if (paraData.runs && paraData.runs.length > 0) {
                      if (paraData.runs.length === 1) {
                        // 单 run：直接设置段落字体
                        const rStyle = resolveStyle(
                          styles,
                          paraData.runs[0].rStyle,
                          DEFAULT_RSTYLE
                        );
                        applyRunStyle(cellPara.font, rStyle);
                      } else {
                        // 多 run：通过 search 定位设置
                        for (const run of paraData.runs) {
                          const runText = run.text || "";
                          if (!runText) continue;
                          const rStyle = resolveStyle(styles, run.rStyle, DEFAULT_RSTYLE);
                          try {
                            const searchResults = cellPara.search(runText, {
                              matchCase: true,
                              matchWholeWord: false,
                            });
                            searchResults.load("items");
                            await context.sync();
                            if (searchResults.items.length > 0) {
                              applyRunStyle(searchResults.items[0].font, rStyle);
                            }
                          } catch (e) {}
                        }
                      }
                    } else if (paraData.text && paraData.rStyle) {
                      // CellParagraph compact form: {text, rStyle} without runs.
                      const rStyle = resolveStyle(styles, paraData.rStyle, DEFAULT_RSTYLE);
                      applyRunStyle(cellPara.font, rStyle);
                    }
                  }
                } else {
                  // 无多段落数据时，使用 cStyle 对齐和 rStyle 字体
                  for (const cellPara of cellBody.paragraphs.items) {
                    cellPara.alignment = getAlignmentValue(cStyle[CSTYLE.ALIGNMENT] || "left");
                    cellPara.firstLineIndent = 0;

                    if (cellData.rStyle) {
                      const rStyle = resolveStyle(styles, cellData.rStyle, DEFAULT_RSTYLE);
                      applyRunStyle(cellPara.font, rStyle);
                    }
                  }
                }
              } catch (e) {
                // 单元格操作可能因合并等原因失败
              }
            }
          }

          // 处理合并单元格
          for (let row = 0; row < tableData.cells.length; row++) {
            for (let col = 0; col < tableData.cells[row].length; col++) {
              const cellData = tableData.cells[row][col];
              if (!cellData || !cellData.cStyle) continue;

              const cStyle = resolveStyle(styles, cellData.cStyle, DEFAULT_CSTYLE);
              const rowSpan = cStyle[CSTYLE.ROW_SPAN] || 1;
              const colSpan = cStyle[CSTYLE.COL_SPAN] || 1;

              // Office.js Word API 不直接支持 cell merge，
              // 需要通过 OOXML 或其他方式实现
              // 这里记录合并信息但跳过合并操作
              if (rowSpan > 1 || colSpan > 1) {
                // TODO: Office.js 对合并操作支持有限
              }
            }
          }

          targetRange = newTable;
          if (i === processedElements.length - 1) {
            const trailingParagraph = targetRange.insertParagraph("", Word.InsertLocation.after);
            const trailingParaID = assignParagraphBookmarkID(trailingParagraph, existingParaIDs);
            if (trailingParaID) {
              insertedParaIDs.push(trailingParaID);
            }
            targetRange = trailingParagraph;
          }
        }
      }

      await context.sync();
      await restoreFollowingBookmark(context, following);
      await ensureAllParagraphsHaveHiddenBookmarks(context);

      const paraCount = jsonData.paragraphs.filter((block) => !Array.isArray(block?.tables)).length;
      const tableCount = jsonData.paragraphs.reduce(
        (count, block) => count + (Array.isArray(block?.tables) ? block.tables.length : 0),
        0
      );
      return {
        success: true,
        message: `文档生成成功！${paraCount} 段落 / ${tableCount} 表格`,
        insertedParaIDs,
        nextInsertScope: "after_paragraph",
      };
    });
  } catch (error) {
    let debugInfo = "";
    try {
      if (error && error.debugInfo) {
        debugInfo = " | " + JSON.stringify(error.debugInfo);
      }
    } catch (e) {
      debugInfo = "";
    }
    const errorCode = error && error.code ? `(${error.code}) ` : "";
    const errorMessage = error && error.message ? error.message : "Unknown";
    return { error: `生成文档失败: ${errorCode}${errorMessage}${debugInfo}${cellInsertionStarted
      ? "。可能已写入部分内容，请重新读取目标单元格后再操作。" : ""}` };
  }
}

/**
 * 应用 run 样式到字体对象
 */
function applyRunStyle(font, rStyle) {
  if (rStyle[RSTYLE.FONT_NAME]) font.name = rStyle[RSTYLE.FONT_NAME];
  if (rStyle[RSTYLE.FONT_SIZE]) font.size = rStyle[RSTYLE.FONT_SIZE];
  font.bold = !!rStyle[RSTYLE.BOLD];
  font.italic = !!rStyle[RSTYLE.ITALIC];
  font.strikeThrough = !!rStyle[RSTYLE.STRIKETHROUGH];
  font.superscript = !!rStyle[RSTYLE.SUPERSCRIPT];
  font.subscript = !!rStyle[RSTYLE.SUBSCRIPT];

  // 下划线
  const underlineType = getUnderlineType(rStyle[RSTYLE.UNDERLINE]);
  font.underline = underlineType;

  // 颜色
  if (rStyle[RSTYLE.COLOR] && rStyle[RSTYLE.COLOR] !== "#000000") {
    font.color = rStyle[RSTYLE.COLOR];
  } else {
    font.color = "#000000";
  }

  // 高亮
  const highlightColor = getHighlightColor(rStyle[RSTYLE.HIGHLIGHT]);
  if (highlightColor) {
    font.highlightColor = highlightColor;
  }
}

/**
 * Replace one paragraph's content while preserving its paragraph mark and
 * paragraph formatting. The caller enables Word change tracking around this
 * operation so the replacement is exposed as native revisions.
 */
async function editDocxParagraph(paraID, runs) {
  const normalizedParaID = normalizeParaID(paraID);
  if (!normalizedParaID) {
    return { success: false, error: "paraID 必须是有效整数" };
  }
  if (!Array.isArray(runs)) {
    return { success: false, error: "runs 必须是数组" };
  }

  const textRuns = [];
  for (const run of runs) {
    if (!run || typeof run !== "object") {
      continue;
    }
    if (run.formula != null || run.formulaError != null) {
      return { success: false, paraID: normalizedParaID, error: "formula 公式 run 当前只支持 WPS 文字加载项" };
    }
    if (run.url && run.text === undefined) {
      return { success: false, paraID: normalizedParaID, error: "edit_document 暂不支持图片 run" };
    }
    if (run.text === undefined || run.text === null || String(run.text).length === 0) {
      continue;
    }
    const text = String(run.text);
    if (/[\r\n]/.test(text)) {
      return { success: false, paraID: normalizedParaID, error: "runs.text 不能包含换行符" };
    }
    if (run.rStyle != null && (!Array.isArray(run.rStyle) || run.rStyle.length !== 11)) {
      return { success: false, paraID: normalizedParaID, error: '字符样式未解析，尚未修改文档；请重新读取文档后再编辑' };
    }
    textRuns.push({ text, rStyle: run.rStyle });
  }

  try {
    return await Word.run(async (context) => {
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load("items");
      await context.sync();
      const paraIDs = await resolveParagraphParaIDs(context, paragraphs.items);
      const targetIndex = paraIDs.findIndex((id) => id === normalizedParaID);
      if (targetIndex < 0) {
        return {
          success: false,
          paraID: normalizedParaID,
          error: `未找到 paraID=${normalizedParaID} 的段落`,
        };
      }

      const paragraph = paragraphs.items[targetIndex];
      const contentRange = paragraph.getRange("Content");
      contentRange.load("text");
      await context.sync();
      const originalText = String(contentRange.text || "");

      if (textRuns.length === 0) {
        contentRange.insertText("", Word.InsertLocation.replace);
      } else {
        let insertedRange = null;
        for (const run of textRuns) {
          insertedRange = insertedRange
            ? insertedRange.insertText(run.text, Word.InsertLocation.end)
            : contentRange.insertText(run.text, Word.InsertLocation.replace);
          if (Array.isArray(run.rStyle)) {
            applyRunStyle(insertedRange.font, resolveStyle({}, run.rStyle, DEFAULT_RSTYLE));
          }
        }
      }
      await context.sync();

      // 不逐个单元格选择正文；写入已经完成，页码读取失败不能把修改报成失败。
      let pageRanges = new Map();
      try {
        pageRanges = await loadParagraphPageRanges(context, [paragraph]);
      } catch (error) {
        console.warn('[editDocxParagraph] 更新后的页码读取失败:', error);
      }

      return {
        success: true,
        paraID: normalizedParaID,
        originalText,
        replacedTextLength: originalText.length,
        paragraph: {
          paraID: normalizedParaID,
          paraIndex: targetIndex,
          ...(pageRanges.get(paragraph) || {}),
        },
      };
    });
  } catch (error) {
    return {
      success: false,
      paraID: normalizedParaID,
      error: error?.message || String(error),
    };
  }
}

function normalizeParaIDList(paraIDs) {
  return [
    ...new Set(
      (Array.isArray(paraIDs) ? paraIDs : []).map((v) => normalizeParaID(v)).filter((v) => v)
    ),
  ];
}

const WORD_INSERT_BREAK_TYPES = Object.freeze({
  wdLineBreak: "line",
  wdPageBreak: "page",
  wdSectionBreakNextPage: "sectionNext",
});

async function insertBreakAfterParagraph(paraID, breakType) {
  const normalizedParaID = normalizeParaID(paraID);
  if (!normalizedParaID) {
    return { success: false, error: "paraID 必须是有效整数" };
  }
  if (!Object.prototype.hasOwnProperty.call(WORD_INSERT_BREAK_TYPES, breakType)) {
    return {
      success: false,
      error: "breakType 必须是 wdLineBreak、wdPageBreak 或 wdSectionBreakNextPage",
    };
  }

  try {
    return await Word.run(async (context) => {
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load("items/uniqueLocalId");
      await context.sync();
      const paraIDs = await resolveParagraphParaIDs(context, paragraphs.items);
      const targetIndex = paraIDs.findIndex((id) => id === normalizedParaID);
      if (targetIndex < 0) {
        return { success: false, error: `未找到 paraID=${normalizedParaID} 的段落` };
      }

      const enumName = WORD_INSERT_BREAK_TYPES[breakType];
      const nativeBreakType = Word.BreakType?.[enumName] || enumName;
      const endRange = paragraphs.items[targetIndex].getRange("End");
      endRange.insertBreak(nativeBreakType, Word.InsertLocation.before);
      await context.sync();

      await ensureAllParagraphsHaveHiddenBookmarks(context);
      const updatedParagraphs = context.document.body.paragraphs;
      updatedParagraphs.load("items/uniqueLocalId");
      await context.sync();
      const updatedIDs = await resolveParagraphParaIDs(context, updatedParagraphs.items);
      const paragraphAfterIndex =
        breakType === "wdLineBreak"
          ? Math.min(targetIndex, Math.max(0, updatedParagraphs.items.length - 1))
          : Math.min(targetIndex + 1, Math.max(0, updatedParagraphs.items.length - 1));
      const paragraphAfterID = updatedIDs[paragraphAfterIndex] || null;
      const paragraphAfter = paragraphAfterID
        ? updatedParagraphs.items[paragraphAfterIndex]
        : null;
      const pageRanges = paragraphAfter
        ? await loadParagraphPageRanges(context, [paragraphAfter])
        : new Map();

      return {
        success: Boolean(paragraphAfterID),
        paraID: Number(normalizedParaID),
        breakType,
        paragraphAfterBreak: paragraphAfterID
          ? {
              paraID: Number(paragraphAfterID),
              paraIndex: paragraphAfterIndex,
              ...(pageRanges.get(paragraphAfter) || {}),
            }
          : null,
        error: paragraphAfterID ? undefined : "插入成功，但无法定位换行后的段落",
      };
    });
  } catch (error) {
    return { success: false, error: error?.message || String(error) };
  }
}

/** Delete one inclusive paraID range; whole tables are deleted structurally. */
async function deleteDocxPara(startParaID, endParaID = null) {
  if (!['number', 'string'].includes(typeof startParaID)
    || (endParaID != null && !['number', 'string'].includes(typeof endParaID))) {
    return { success: false, deletedCount: 0, message: '只接受 startParaID/endParaID，不接受 paraIDs 列表' };
  }
  const startID = normalizeParaID(startParaID);
  const endID = endParaID == null ? startID : normalizeParaID(endParaID);
  const result = { success: false, deletedCount: 0, deletedTableCount: 0,
    deletedParaIDs: [], failedParaIDs: [], missingParaIDs: [] };
  if (!startID || !endID || startID === '0' || endID === '0') {
    return { ...result, message: '必须提供有效的 startParaID/endParaID；不接受 paraIDs 列表或索引' };
  }
  try {
    return await Word.run(async context => {
      const paragraphs = context.document.body.paragraphs;
      const tables = context.document.body.tables;
      paragraphs.load('items/text');
      tables.load('items/nestingLevel');
      await context.sync();
      const ids = await resolveParagraphParaIDs(context, paragraphs.items);
      const first = ids.indexOf(startID);
      const last = ids.indexOf(endID);
      result.missingParaIDs = [...new Set([startID, endID])].filter(id => !ids.includes(id));
      if (result.missingParaIDs.length) return { ...result, message: '起止 paraID 未找到；请重新读取文档' };
      if (last < first) return { ...result, message: 'endParaID 在文档中早于 startParaID' };
      result.requestedCount = last - first + 1;
      result.replacementInsertParaID = first > 0 ? ids[first - 1] : '0';
      if (!result.replacementInsertParaID) return { ...result, message: '无法确定范围之前的插入锚点' };

      const tableParagraphs = tables.items.map(table => {
        const items = table.getRange('Whole').paragraphs;
        items.load('items/uniqueLocalId');
        return { table, items };
      });
      await context.sync();
      const selectedTables = [];
      for (const item of tableParagraphs) {
        const tableIDs = await resolveParagraphParaIDs(context, item.items.items);
        const start = ids.indexOf(tableIDs[0]);
        const end = ids.indexOf(tableIDs[tableIDs.length - 1]);
        if (start < 0 || end < start) return { ...result, message: '无法确定表格的完整段落范围；请重新读取文档' };
        if (start > last || end < first) continue;
        if (start < first || end > last) {
          return { ...result, message: '删除范围只覆盖了部分表格；请使用完整表格的 paraID/endParaID，或表格外的起止段落' };
        }
        selectedTables.push({ table: item.table, start, end, level: item.table.nestingLevel });
      }
      const outerTables = selectedTables.filter(item => !selectedTables.some(other =>
        other !== item && other.start <= item.start && other.end >= item.end
        && (other.start < item.start || other.end > item.end || other.level < item.level)
      )).sort((a, b) => a.start - b.start);
      const operations = [];
      let cursor = first;
      for (const table of outerTables) {
        if (cursor < table.start) operations.push({ start: cursor, end: table.start - 1 });
        operations.push({ ...table, tableCount: selectedTables.filter(t => t.start >= table.start && t.end <= table.end).length });
        cursor = table.end + 1;
      }
      if (cursor <= last) operations.push({ start: cursor, end: last });
      for (const operation of operations) {
        if (!operation.table) {
          operation.range = paragraphs.items[operation.start].getRange('Whole')
            .expandTo(paragraphs.items[operation.end].getRange('Whole'));
        }
      }

      const targets = ids.slice(first, last + 1);
      const following = followingBookmark(paragraphs.items, ids, last + 1);
      for (const operation of operations.reverse()) {
        try {
          for (let i = operation.start; i <= operation.end; i++) {
            const names = await collectWenceParaIDBookmarkNames(context, paragraphs.items[i]);
            await deleteWenceParaIDBookmarks(context, names.filter(name => parseParaIDFromBookmarkName(name) === ids[i]));
          }
          if (operation.table) operation.table.delete();
          else operation.range.delete();
          await context.sync();
          result.deletedCount += operation.end - operation.start + 1;
          result.deletedParaIDs.push(...ids.slice(operation.start, operation.end + 1).filter(Boolean));
          result.deletedTableCount += operation.tableCount || 0;
        } catch (error) {
          return { ...result, deletedCount: null, requiresRead: true,
            failedParaIDs: targets.filter(id => id && !result.deletedParaIDs.includes(id)),
            message: `范围删除结果未确认：${error.message}` };
        }
      }
      await restoreFollowingBookmark(context, following);
      return { ...result, success: true, message: `已删除范围内 ${result.deletedCount} 个段落、${result.deletedTableCount} 个表格` };
    });
  } catch (error) {
    return { ...result, requiresRead: true, message: `无法删除范围：${error.message}` };
  }
}

async function copyDocxRange(startParaID, endParaID, insertID, isCurrent) {
  const startID = normalizeParaID(startParaID);
  const endID = normalizeParaID(endParaID);
  const anchorID = normalizeParaID(insertID);
  return Word.run(async (context) => {
    const body = context.document.body;
    const paragraphs = body.paragraphs;
    const tables = body.tables;
    paragraphs.load('items/uniqueLocalId');
    tables.load('items');
    await context.sync();
    const ids = await resolveParagraphParaIDs(context, paragraphs.items);
    const first = ids.indexOf(startID);
    const last = ids.indexOf(endID);
    const anchor = anchorID === '0' ? -1 : ids.indexOf(anchorID);
    if (!startID || !endID || first < 0 || last < first) {
      throw new Error('源范围的起止段落无效，请重新读取段落 ID。');
    }
    if (anchorID !== '0' && (!anchorID || anchor < 0)) throw new Error('未找到目标文档的插入锚点。');
    if (first <= anchor && anchor < last) throw new Error('插入位置不能位于复制范围内部。');

    const tableRanges = tables.items.map(table => {
      const range = table.getRange('Whole');
      const members = range.paragraphs;
      members.load('items/uniqueLocalId');
      return { range, members };
    });
    if (tableRanges.length) await context.sync();
    let start = paragraphs.items[first].getRange('Whole');
    let end = paragraphs.items[last].getRange('Whole');
    let target = anchor === -1 ? body.getRange('Start') : paragraphs.items[anchor].getRange('After');
    for (const { range, members } of tableRanges) {
      const tableIDs = await resolveParagraphParaIDs(context, members.items);
      const tableStart = ids.indexOf(tableIDs[0]);
      const tableEnd = ids.indexOf(tableIDs.at(-1));
      if (tableStart < 0 || tableEnd < tableStart) throw new Error('无法确定表格的完整范围。');
      if (tableStart <= last && tableEnd >= first) {
        if (first > tableStart || last < tableEnd) throw new Error('复制范围只覆盖了部分表格，请选择完整表格。');
        if (first === tableStart) start = range;
        if (last === tableEnd) end = range;
      }
      if (tableStart <= anchor && anchor <= tableEnd) {
        if (anchor !== tableEnd) throw new Error('插入锚点位于表格内部。');
        target = range.getRange('After');
      }
    }
    const source = start.expandTo(end).getOoxml();
    await context.sync();
    if (!isCurrent()) return false;
    if (!source.value) throw new Error('无法读取源范围的原生格式。');
    const { ooxml } = removeWenceParaIDBookmarksFromOoxml(source.value);
    target.insertOoxml(ooxml, 'Replace');
    await context.sync();
    return true;
  });
}

async function findParaIndexRangeByParaIDs(startParaID, endParaID = null) {
  const startID = normalizeParaID(startParaID);
  let endID = normalizeParaID(endParaID);
  if (!startID) {
    return { success: false, error: "startParaID/endParaID 必须是有效段落ID" };
  }
  if (!endID) {
    endID = startID;
  }

  try {
    return await Word.run(async (context) => {
      const allParas = context.document.body.paragraphs;
      allParas.load("items");
      await context.sync();
      const allParaIDs = await resolveParagraphParaIDs(context, allParas.items);

      const total = allParas.items.length;
      let startParaIndex = -1;
      let endParaIndex = -1;

      for (let idx = 0; idx < total; idx++) {
        const paraID = allParaIDs[idx];
        if (startParaIndex < 0 && paraID && paraID === startID) {
          startParaIndex = idx;
        }
        if (endParaIndex < 0 && paraID && paraID === endID) {
          endParaIndex = idx;
        }
        if (startParaIndex >= 0 && endParaIndex >= 0) {
          break;
        }
      }

      if (startParaIndex < 0) {
        return { success: false, error: `未找到 startParaID=${startID} 对应段落` };
      }
      if (endParaIndex < 0) {
        endParaIndex = startParaIndex;
      }
      if (endParaIndex < startParaIndex) {
        const tmp = startParaIndex;
        startParaIndex = endParaIndex;
        endParaIndex = tmp;
      }

      return {
        success: true,
        startParaIndex,
        endParaIndex,
      };
    });
  } catch (e) {
    return { success: false, error: `按 paraID 定位段落失败: ${e.message}` };
  }
}

// ============== 导出 ==============

export default {
  parseDocxToJSON,
  parseDocxToJSONLightweight,
  generateDocxFromJSON,
  editDocxParagraph,
  deleteDocxPara,
  insertBreakAfterParagraph,
  cleanText,
  deduplicateStyles,
  resolveStyle,
  PSTYLE,
  RSTYLE,
  CSTYLE,
  makePStyle,
  makeRStyle,
  makeCStyle,
  getAlignmentName,
  getAlignmentValue,
  getVerticalAlignmentName,
  getVerticalAlignmentValue,
  getUnderlineValue,
  getUnderlineType,
  getFontReadProperties,
  getLoadedUnderlineColor,
  getLoadedParagraphPageRange,
  getParagraphLocationByParaID,
  getHighlightValue,
  getHighlightColor,
  getImageExportTempDir,
  getProjectDataDirFromTempDir,
  resolveImagePathForInsert,
  exportImageToTemp,
  appendParagraphInlinePictureRuns,
  loadImageAsBase64ForInsert,
  findParaIndexRangeByParaIDs,
  isDocumentStartInsertParaID,
  expandOrderedDocumentBlocks,
  orderReadDocumentBlocks,
  applyGeneratedParagraphStyle,
};

export {
  copyDocxRange,
  parseDocxToJSON,
  parseDocxToJSONLightweight,
  generateDocxFromJSON,
  editDocxParagraph,
  deleteDocxPara,
  insertBreakAfterParagraph,
  cleanText,
  deduplicateStyles,
  resolveStyle,
  PSTYLE,
  RSTYLE,
  CSTYLE,
  makePStyle,
  makeRStyle,
  makeCStyle,
  getAlignmentName,
  getAlignmentValue,
  getVerticalAlignmentName,
  getVerticalAlignmentValue,
  getUnderlineValue,
  getUnderlineType,
  getFontReadProperties,
  getLoadedUnderlineColor,
  getLoadedParagraphPageRange,
  getParagraphLocationByParaID,
  getHighlightValue,
  getHighlightColor,
  getImageExportTempDir,
  getProjectDataDirFromTempDir,
  resolveImagePathForInsert,
  exportImageToTemp,
  appendParagraphInlinePictureRuns,
  loadImageAsBase64ForInsert,
  findParaIndexRangeByParaIDs,
  isDocumentStartInsertParaID,
  expandOrderedDocumentBlocks,
  orderReadDocumentBlocks,
  applyGeneratedParagraphStyle,
  resolveParagraphParaIDs,
};
