/**
 * WPS Word 文档与 JSON 双向转换工具
 *
 * 功能：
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
 *         { formula: "x^2" }, // 写入原生公式时提供 LaTeX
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
 * 和 tocFieldCode。读取原生公式时返回编辑器提供的 text，并标记 isFormula。
 * 这些读取元数据不属于后端生成用的 DocumentOutput。
 */

import { canInsertFormula, insertFormula, prepareFormula, readFormulaRanges } from './documentFormula.js';

// ============== 格式转换辅助函数 ==============

// 样式数组索引常量
const PSTYLE = {
  ALIGNMENT: 0,
  LINE_SPACING: 1,
  INDENT_LEFT: 2,
  INDENT_RIGHT: 3,
  INDENT_FIRST_LINE: 4,
  SPACE_BEFORE: 5,
  SPACE_AFTER: 6,
  STYLE_NAME: 7,
  LINE_SPACING_RULE: 8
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
  SUBSCRIPT: 10
};

const CSTYLE = {
  ROW_SPAN: 0,
  COL_SPAN: 1,
  ALIGNMENT: 2,
  VERTICAL_ALIGNMENT: 3
};

// 默认样式值
const DEFAULT_PSTYLE = ['left', 0, 0, 0, 0, 0, 0, '', 0];
const DEFAULT_RSTYLE = ['', 12, false, false, 0, '#000000', '#000000', 0, false, false, false];
const DEFAULT_CSTYLE = [1, 1, 'left', 'center'];
const DEFAULT_IMAGE_PSTYLE = ['center', 0, 0, 0, 0, 0, 0, '', 0];

function isEmptyParagraph(para) {
  return !!(para && Array.isArray(para.runs) && para.runs.length === 0);
}

/**
 * Normalize an inline image run so WPS and Microsoft Word expose the same
 * shape. Inline pictures do not have floating-position properties; keep them
 * explicitly as null instead of omitting them.
 */
function makeInlineImageRun(image) {
  return {
    type: 'inline',
    width: image?.width ?? null,
    height: image?.height ?? null,
    left: null,
    top: null,
    wrapType: null,
    altText: image?.altText ?? '',
    url: image?.url ?? null
  };
}

/**
 * WPS 将嵌入式图片暴露为 Characters 集合中的一个占位字符。
 * 在部分版本中这个占位字符的 Text 是 ASCII `/`（而不是 Word 常见的
 * 对象占位符），如果直接按普通字符解析，就会在图片旁边生成一个斜杠。
 * 图片本身会单独作为 image run 添加，因此这里需要把落在图片 Range 内的
 * 字符过滤掉。
 */
function isCharacterInsideInlineImage(char, inlineImages) {
  if (!char || !Array.isArray(inlineImages) || inlineImages.length === 0) {
    return false;
  }

  const charStart = Number(char.Start);
  if (!Number.isFinite(charStart)) {
    return false;
  }
  const rawCharEnd = Number(char.End);
  const charEnd = Number.isFinite(rawCharEnd) && rawCharEnd > charStart ? rawCharEnd : charStart + 1;

  return inlineImages.some((image) => {
    const imageStart = Number(image?.rangeStart);
    const imageEnd = Number(image?.rangeEnd);
    if (!Number.isFinite(imageStart)) {
      return false;
    }
    // 正常情况下 Range.End > Range.Start，可以按区间判断。少数 WPS
    // 版本只返回了图片锚点的 Start，此时仅过滤与锚点同位置的 `/` 占位符。
    if (!Number.isFinite(imageEnd) || imageEnd <= imageStart) {
      return char.Text === '/' && charStart === imageStart;
    }
    return charStart < imageEnd && charEnd > imageStart;
  });
}

function normalizeParagraphParaID(value) {
  if (typeof value === 'number') {
    return Number.isSafeInteger(value) && value !== 0 ? value : null;
  }
  if (typeof value === 'string' && /^[+-]?\d+$/.test(value.trim())) {
    const parsed = Number(value.trim());
    return Number.isSafeInteger(parsed) && parsed !== 0 ? parsed : null;
  }
  return null;
}

function getParagraphParaID(para) {
  if (!para) {
    return null;
  }

  try {
    const paraID = normalizeParagraphParaID(para.ParaID);
    if (paraID !== null) {
      return paraID;
    }
  } catch (e) {
    void e;
  }

  try {
    const paraID = normalizeParagraphParaID(para.ID);
    if (paraID !== null) {
      return paraID;
    }
  } catch (e) {
    void e;
  }

  return null;
}

const WPS_ACTIVE_END_PAGE_NUMBER = 3;

/**
 * Read a paragraph's physical start/end pages through the native WPS Range API.
 * Return an empty object when WPS cannot provide both values.
 */
function getParagraphPageRange(doc, paraRange) {
  try {
    const start = Number(paraRange?.Start);
    const rawEnd = Number(paraRange?.End);
    if (!doc || !Number.isFinite(start) || !Number.isFinite(rawEnd)) {
      return {};
    }

    // Exclude the paragraph mark from the end probe while keeping empty paragraphs valid.
    const end = Math.max(start, rawEnd - 1);
    const startRange = doc.Range(start, start);
    const endRange = doc.Range(end, end);
    const pageStart = Number(startRange.Information(WPS_ACTIVE_END_PAGE_NUMBER));
    const pageEnd = Number(endRange.Information(WPS_ACTIVE_END_PAGE_NUMBER));

    if (!Number.isInteger(pageStart) || pageStart < 1 || !Number.isInteger(pageEnd) || pageEnd < 1) {
      return {};
    }

    return { pageStart, pageEnd };
  } catch (e) {
    return {};
  }
}

function getParagraphLocation(doc, paragraph, paraIndex) {
  if (!paragraph || !Number.isInteger(paraIndex) || paraIndex < 0) {
    return null;
  }
  const paraID = getParagraphParaID(paragraph);
  if (paraID === null) {
    return null;
  }
  const pages = getParagraphPageRange(doc, paragraph.Range);
  return {
    paraID,
    paraIndex,
    pageStart: pages.pageStart ?? null,
    pageEnd: pages.pageEnd ?? null
  };
}

function getParagraphLocationAtPosition(doc, position) {
  const total = Number(doc?.Paragraphs?.Count || 0);
  let fallback = null;
  for (let index = 1; index <= total; index++) {
    try {
      const paragraph = doc.Paragraphs.Item(index);
      const start = Number(paragraph.Range.Start);
      const end = Number(paragraph.Range.End);
      if (!Number.isFinite(start) || !Number.isFinite(end)) {
        continue;
      }
      if (start <= position && position < end) {
        return getParagraphLocation(doc, paragraph, index - 1);
      }
      if (start <= position) {
        fallback = getParagraphLocation(doc, paragraph, index - 1) || fallback;
      }
    } catch (error) {
      void error;
    }
  }
  return fallback;
}

function findParagraphAfterBreak(doc, position, pageBeforeBreak, breakType) {
  const total = Number(doc?.Paragraphs?.Count || 0);
  let positionCandidate = null;
  let lastCandidate = null;
  for (let index = 1; index <= total; index++) {
    try {
      const paragraph = doc.Paragraphs.Item(index);
      const start = Number(paragraph.Range.Start);
      const end = Number(paragraph.Range.End);
      const location = getParagraphLocation(doc, paragraph, index - 1);
      if (!location) {
        continue;
      }
      lastCandidate = location;
      if (
        breakType !== 'wdLineBreak' &&
        Number.isInteger(pageBeforeBreak) &&
        Number.isInteger(location.pageStart) &&
        location.pageStart > pageBeforeBreak &&
        end >= position
      ) {
        return location;
      }
      const isAfterBreakPosition = breakType === 'wdLineBreak'
        ? Number.isFinite(start) && Number.isFinite(end) && start <= position && end >= position
        : Number.isFinite(start) && start >= position;
      if (!positionCandidate && isAfterBreakPosition) {
        positionCandidate = location;
      }
    } catch (error) {
      void error;
    }
  }
  return positionCandidate || lastCandidate;
}

// ============== 样式去重与解析 ==============

/**
 * 创建样式注册表
 */
function createStyleRegistry() {
  return {
    _maps: { p: new Map(), r: new Map(), c: new Map(), t: new Map() },
    _counts: { p: 0, r: 0, c: 0, t: 0 },
    _prefixes: { p: 'pS_', r: 'rS_', c: 'cS_', t: 'tS_' },
    styles: {}
  };
}

/**
 * 注册样式并返回引用ID，相同样式返回同一ID
 */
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

/**
 * 解析样式引用：字符串则查字典，数组则直接使用（向后兼容）
 */
function resolveStyle(styles, ref, defaultStyle) {
  if (!ref) {
    return defaultStyle;
  }
  if (Array.isArray(ref)) {
    return ref;
  }
  if (typeof ref === 'string' && styles && styles[ref]) {
    return styles[ref];
  }
  return defaultStyle;
}

function normalizeDocumentJsonInput(jsonData) {
  if (
    jsonData &&
    typeof jsonData === 'object' &&
    !jsonData.paragraphs &&
    !jsonData.tables &&
    jsonData.document &&
    typeof jsonData.document === 'object'
  ) {
    return {
      ...jsonData.document,
      insertParaID: jsonData.insertParaID ?? jsonData.document.insertParaID,
      insertScope: jsonData.insertScope ?? jsonData.document.insertScope,
      docId: jsonData.docId ?? jsonData.document.docId
    };
  }
  return jsonData;
}

function expandOrderedDocumentBlocks(blocks) {
  const elements = [];
  for (const block of Array.isArray(blocks) ? blocks : []) {
    if (block && Array.isArray(block.tables)) {
      for (const table of block.tables) {
        elements.push({ type: 'table', data: table });
      }
    } else {
      elements.push({ type: 'paragraph', data: block });
    }
  }
  return elements;
}

function stripRedundantReadTableTextFields(documentJson) {
  for (const block of Array.isArray(documentJson?.paragraphs) ? documentJson.paragraphs : []) {
    if (!Array.isArray(block?.tables)) {
      continue;
    }
    for (const table of block.tables) {
      for (const row of Array.isArray(table?.cells) ? table.cells : []) {
        for (const cell of Array.isArray(row) ? row : []) {
          if (!cell || typeof cell !== 'object') {
            continue;
          }
          if ((!Array.isArray(cell.paragraphs) || cell.paragraphs.length === 0) && cell.text) {
            cell.paragraphs = [{
              runs: [{ text: cleanCellText(String(cell.text)), rStyle: cell.rStyle || null }]
            }];
          }
          if (!Array.isArray(cell.paragraphs) || cell.paragraphs.length === 0) {
            continue;
          }
          for (const paragraph of cell.paragraphs) {
            if (!paragraph || typeof paragraph !== 'object') {
              continue;
            }
            const fallbackText = cleanCellText(String(paragraph.text || ''));
            if (
              fallbackText &&
              (!Array.isArray(paragraph.runs) || !paragraph.runs.some((run) => run?.text || run?.formula || run?.formulaError))
            ) {
              paragraph.runs = [{ text: fallbackText, rStyle: paragraph.rStyle || cell.rStyle || null }];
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
 * 将 read_document 解析阶段的旧版 paragraphs/tables 并列结构转换为
 * generate_document 使用的单一有序 paragraphs 内容流。
 *
 * 普通项仍是段落，表格项为 { tables: [...] }。表格内的物理段落由表格块
 * 完整表示，因此不会在顶层 paragraphs 中重复返回。
 */
function orderReadDocumentBlocks(documentJson) {
  if (!documentJson || typeof documentJson !== 'object') {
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
      const end = Number.isInteger(table?.endParaIndex) && table.endParaIndex >= start
        ? table.endParaIndex
        : start;
      return start === null ? null : { start, end };
    })
    .filter(Boolean);

  const positioned = [];
  const unpositioned = [];
  let sequence = 0;

  for (const paragraph of paragraphs) {
    if (!paragraph || typeof paragraph !== 'object' || Array.isArray(paragraph.tables)) {
      if (paragraph && typeof paragraph === 'object') {
        unpositioned.push({ sequence: sequence++, block: paragraph });
      }
      continue;
    }

    const paraIndex = Number.isInteger(paragraph.paraIndex) ? paragraph.paraIndex : null;
    const isTableParagraph = paragraph.inTable === true || (
      paraIndex !== null && tableRanges.some(({ start, end }) => paraIndex >= start && paraIndex <= end)
    );
    if (isTableParagraph) {
      continue;
    }

    if (paraIndex === null || paraIndex < 0) {
      unpositioned.push({ sequence: sequence++, block: paragraph });
    } else {
      positioned.push({ paraIndex, kindOrder: 1, sequence: sequence++, block: paragraph });
    }
  }

  for (const table of tables) {
    if (!table || typeof table !== 'object') {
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
    left.paraIndex - right.paraIndex ||
    left.kindOrder - right.kindOrder ||
    left.sequence - right.sequence
  ));
  unpositioned.sort((left, right) => left.sequence - right.sequence);

  const result = {
    ...documentJson,
    paragraphs: [
      ...positioned.map((item) => item.block),
      ...unpositioned.map((item) => item.block)
    ]
  };
  delete result.tables;
  return stripRedundantReadTableTextFields(result);
}

function revealInsertedRange(doc, startPos, endPos) {
  try {
    const safeEnd = Math.max(startPos, endPos - 1);
    const insertedRange = doc.Range(startPos, safeEnd);
    insertedRange.Select();

    try {
      const activeWindow = window.Application?.ActiveWindow;
      if (activeWindow?.ScrollIntoView) {
        activeWindow.ScrollIntoView(insertedRange, true);
      }
    } catch (e) {
      void e;
    }
  } catch (e) {
    console.warn('[generateDocxFromJSON] 定位到新插入内容失败:', e);
  }
}

function isDocumentStartInsertParaID(value) {
  return value === 0 || (typeof value === 'string' && value.trim() === '0');
}

/**
 * 对 parseDocxToJSON 的结果进行样式去重
 */
function deduplicateStyles(result) {
  const registry = createStyleRegistry();

  if (result.paragraphs) {
    // A paragraph without a real WPS ParaID/ID is treated as blank and must
    // never be exposed to the agent. In particular, do not substitute paraIndex.
    result.paragraphs = result.paragraphs.filter((para) => normalizeParagraphParaID(para?.paraID) !== null);
    for (const para of result.paragraphs) {
      if (para.pStyle && Array.isArray(para.pStyle)) {
        para.pStyle = registerStyle(registry, 'p', para.pStyle);
      }
      if (para.runs) {
        for (const run of para.runs) {
          if (run.rStyle && Array.isArray(run.rStyle)) {
            run.rStyle = registerStyle(registry, 'r', run.rStyle);
          }
        }
      }
    }
  }

  if (result.tables) {
    for (const table of result.tables) {
      if (table.tStyle && Array.isArray(table.tStyle)) {
        table.tStyle = registerStyle(registry, 't', table.tStyle);
      }
      if (table.cells) {
        for (const row of table.cells) {
          for (const cell of row) {
            if (cell.cStyle && Array.isArray(cell.cStyle)) {
              cell.cStyle = registerStyle(registry, 'c', cell.cStyle);
            }
            if (cell.rStyle && Array.isArray(cell.rStyle)) {
              cell.rStyle = registerStyle(registry, 'r', cell.rStyle);
            }
            if (cell.paragraphs) {
              cell.paragraphs = cell.paragraphs.filter(
                (para) => normalizeParagraphParaID(para?.paraID) !== null
              );
              if (cell.paragraphs.length === 0) {
                delete cell.paragraphs;
                continue;
              }
              for (const para of cell.paragraphs) {
                if (para.pStyle && Array.isArray(para.pStyle)) {
                  para.pStyle = registerStyle(registry, 'p', para.pStyle);
                }
                if (para.runs) {
                  for (const run of para.runs) {
                    if (run.rStyle && Array.isArray(run.rStyle)) {
                      run.rStyle = registerStyle(registry, 'r', run.rStyle);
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

/**
 * 创建段落样式数组
 */
function makePStyle(alignment, lineSpacing, indentLeft, indentRight, indentFirstLine, spaceBefore, spaceAfter, styleName) {
  return [alignment, lineSpacing, indentLeft, indentRight, indentFirstLine, spaceBefore, spaceAfter, styleName];
}

function readParagraphPStyle(para) {
  const paraFormat = para?.Format;
  let styleName = '';
  try {
    styleName = para?.Style?.NameLocal || para?.Style?.Name || '';
  } catch (e) {}
  return [
    getAlignmentName(paraFormat?.Alignment),
    paraFormat?.LineSpacing || 0,
    paraFormat?.LeftIndent || 0,
    paraFormat?.RightIndent || 0,
    paraFormat?.FirstLineIndent || 0,
    paraFormat?.SpaceBefore || 0,
    paraFormat?.SpaceAfter || 0,
    styleName,
    paraFormat?.LineSpacingRule || 0
  ];
}

/**
 * 创建字符样式数组
 */
function makeRStyle(fontName, fontSize, bold, italic, underline, underlineColor, color, highlight, strikethrough, superscript, subscript) {
  return [fontName, fontSize, bold, italic, underline, underlineColor, color, highlight, strikethrough, superscript, subscript];
}

/**
 * 创建单元格样式数组
 */
function makeCStyle(rowSpan, colSpan, alignment, verticalAlignment) {
  return [rowSpan, colSpan, alignment, verticalAlignment];
}

/**
 * 对齐方式：值 -> 名称
 */
function getAlignmentName(alignment) {
  const map = { 0: 'left', 1: 'center', 2: 'right', 3: 'justify', 4: 'distribute' };
  return map[alignment] || 'left';
}

/**
 * 对齐方式：名称 -> 值
 */
function getAlignmentValue(alignment) {
  if (typeof alignment === 'number') {
    return alignment;
  }
  const map = { left: 0, center: 1, right: 2, justify: 3, distribute: 4 };
  return map[alignment] ?? 0;
}

/**
 * Apply a resolved pStyle to the paragraph at a document position. WPS may
 * rebuild paragraph boundaries after a tracked paragraph mark is inserted,
 * so callers can safely apply this both before and after completing insertion.
 */
function applyParagraphStyleAtPosition(doc, position, pStyle) {
  try {
    const paragraph = doc.Range(position, position).Paragraphs.Item(1);
    if (!paragraph) {
      return false;
    }

    const style = Array.isArray(pStyle) ? pStyle : DEFAULT_PSTYLE;
    const styleName = style[PSTYLE.STYLE_NAME] || '';
    if (styleName) {
      try {
        paragraph.Style = styleName;
      } catch (error) {
        console.warn('应用样式失败:', error);
      }
    }

    const paraFormat = paragraph.Format;
    paraFormat.Alignment = getAlignmentValue(style[PSTYLE.ALIGNMENT] || 'left');
    paraFormat.LeftIndent = style[PSTYLE.INDENT_LEFT] || 0;
    paraFormat.RightIndent = style[PSTYLE.INDENT_RIGHT] || 0;
    paraFormat.FirstLineIndent = style[PSTYLE.INDENT_FIRST_LINE] || 0;
    paraFormat.SpaceBefore = style[PSTYLE.SPACE_BEFORE] || 0;
    paraFormat.SpaceAfter = style[PSTYLE.SPACE_AFTER] || 0;

    const lineSpacing = style[PSTYLE.LINE_SPACING] || 0;
    const lineSpacingRule = style[PSTYLE.LINE_SPACING_RULE] || 0;
    try {
      if (lineSpacingRule >= 3 && lineSpacing > 0) {
        paraFormat.LineSpacing = lineSpacing;
        paraFormat.LineSpacingRule = lineSpacingRule;
      } else {
        // 0/1/2 are single, 1.5 and double spacing. Assign 0 explicitly so
        // an inserted paragraph does not retain the anchor's spacing rule.
        paraFormat.LineSpacingRule = lineSpacingRule;
      }
    } catch (error) {
      console.warn('设置行距失败:', error);
    }
    return true;
  } catch (error) {
    console.warn('设置段落格式失败:', error);
    return false;
  }
}

/**
 * 表格对齐方式：值 -> 名称
 */
function getTableAlignmentName(alignment) {
  const map = { 0: 'left', 1: 'center', 2: 'right' };
  return map[alignment] || 'center';
}

/**
 * 表格对齐方式：名称 -> 值
 */
function getTableAlignmentValue(alignment) {
  if (typeof alignment === 'number') {
    return alignment;
  }
  const map = { left: 0, center: 1, right: 2 };
  return map[alignment] ?? 1;
}

/**
 * 单元格垂直对齐：值 -> 名称
 */
function getCellVerticalAlignmentName(alignment) {
  const map = { 0: 'top', 1: 'center', 2: 'bottom' };
  return map[alignment] || 'center';
}

/**
 * 单元格垂直对齐：名称 -> 值
 */
function getCellVerticalAlignmentValue(alignment) {
  if (typeof alignment === 'number') {
    return alignment;
  }
  const map = { top: 0, center: 1, bottom: 2 };
  return map[alignment] ?? 1;
}

/**
 * 图片环绕方式：值 -> 名称
 */
function getWrapTypeName(wrapType) {
  const map = {
    0: 'inline',
    1: 'topBottom',
    2: 'square',
    3: 'none',
    4: 'tight',
    5: 'through',
    6: 'behindText',
    7: 'inFrontOfText'
  };
  return map[wrapType] || 'square';
}

/**
 * 图片环绕方式：名称 -> 值
 */
function getWrapTypeValue(wrapType) {
  const map = {
    inline: 0,
    topBottom: 1,
    square: 2,
    none: 3,
    tight: 4,
    through: 5,
    behindText: 6,
    inFrontOfText: 7
  };
  return map[wrapType] || 2;
}

/**
 * 制表位对齐：值 -> 名称
 */
function getTabAlignmentName(alignment) {
  const map = { 0: 'left', 1: 'center', 2: 'right', 3: 'decimal', 4: 'bar', 5: 'list' };
  return map[alignment] || 'left';
}

/**
 * 制表位对齐：名称 -> 值
 */
function getTabAlignmentValue(alignment) {
  const map = { left: 0, center: 1, right: 2, decimal: 3, bar: 4, list: 5 };
  return map[alignment] || 0;
}

/**
 * 制表位前导符：值 -> 名称
 */
function getTabLeaderName(leader) {
  const map = { 0: 'none', 1: 'dots', 2: 'dashes', 3: 'lines', 4: 'heavy', 5: 'middleDot' };
  return map[leader] || 'none';
}

/**
 * 制表位前导符：名称 -> 值
 */
function getTabLeaderValue(leader) {
  const map = { none: 0, dots: 1, dashes: 2, lines: 3, heavy: 4, middleDot: 5 };
  return map[leader] || 0;
}

/**
 * 颜色值 -> RGB 字符串
 */
function getRGBColor(colorValue) {
  if (!colorValue || colorValue === 0) {
    return '#000000';
  }
  try {
    const r = colorValue & 0xff;
    const g = (colorValue >> 8) & 0xff;
    const b = (colorValue >> 16) & 0xff;
    return `#${r.toString(16).padStart(2, '0')}${g.toString(16).padStart(2, '0')}${b.toString(16).padStart(2, '0')}`;
  } catch (e) {
    return '#000000';
  }
}

/**
 * RGB 字符串 -> 颜色值
 */
function parseRGBColor(colorStr) {
  if (!colorStr || colorStr === '#000000') {
    return 0;
  }
  try {
    const hex = colorStr.replace('#', '');
    const r = parseInt(hex.substring(0, 2), 16);
    const g = parseInt(hex.substring(2, 4), 16);
    const b = parseInt(hex.substring(4, 6), 16);
    return r + (g << 8) + (b << 16);
  } catch (e) {
    return 0;
  }
}

/**
 * 清理文本中的特殊字符
 * - \u0007: 表格单元格结束符
 * - \u0001: 域占位符
 * - \f: 分页符
 * - \r: 末尾回车
 */
function cleanText(text) {
  if (!text) {
    return '';
  }
  return text
    .replace(/\u0007/g, '')
    .replace(/\f/g, '')
    .replace(/\r$/, '');
}

/**
 * 清理单元格文本末尾的特殊字符
 */
function cleanCellText(text) {
  if (!text) {
    return '';
  }
  return text.replace(/[\r\n\u0007\u0001]+$/g, '');
}

/**
 * CellParagraph supports both the full {runs:[...]} form and the compact
 * {text, rStyle} form. The backend schema keeps paragraph.text even when
 * runs is empty, so WPS generation must not treat that paragraph as blank.
 */
function getCellParagraphRuns(paragraph) {
  if (!paragraph || typeof paragraph !== 'object') {
    return [];
  }
  if (Array.isArray(paragraph.runs) && paragraph.runs.length > 0) {
    return paragraph.runs;
  }
  const text = cleanCellText(String(paragraph.text || ''));
  return text ? [{ text, rStyle: paragraph.rStyle || null }] : [];
}

function getDocumentUsableWidth(doc) {
  let pageWidth = 425;
  try {
    const pageSetup = doc && doc.PageSetup;
    if (pageSetup) {
      const rawPageWidth = Number(pageSetup.PageWidth) || 0;
      const leftMargin = Number(pageSetup.LeftMargin) || 0;
      const rightMargin = Number(pageSetup.RightMargin) || 0;
      const usableWidth = rawPageWidth - leftMargin - rightMargin;
      if (usableWidth > 0) {
        pageWidth = usableWidth;
      }
    }
  } catch (e) {}
  return pageWidth;
}

function parsePositiveNumber(value) {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function isLikelyAbsolutePath(path) {
  if (!path) {
    return false;
  }
  return (
    path.startsWith('/') ||
    path.startsWith('\\\\') ||
    /^[A-Za-z]:[\\/]/.test(path)
  );
}

function getProjectDataDirFromTempDir() {
  const tempDir = getImageExportTempDir().replace(/\\/g, '/');
  if (/\/temp$/i.test(tempDir)) {
    return tempDir.replace(/\/temp$/i, '');
  }
  return '';
}

function normalizeFileUrlToLocalPath(fileUrl) {
  try {
    const u = new URL(fileUrl);
    let normalized = decodeURIComponent(u.pathname || '');
    if (u.host) {
      normalized = `//${u.host}${normalized}`;
    }
    // file:///C:/a.png -> C:/a.png
    if (/^\/[A-Za-z]:\//.test(normalized)) {
      normalized = normalized.slice(1);
    }
    return normalized;
  } catch (e) {
    return String(fileUrl || '').replace(/^file:\/\//i, '');
  }
}

function resolveImagePathForInsert(pathValue) {
  const rawPath = String(pathValue || '').trim();
  if (!rawPath) {
    return '';
  }

  // 网络图片保持原样
  if (/^https?:\/\//i.test(rawPath)) {
    return rawPath;
  }

  let normalized = rawPath;
  if (/^file:\/\//i.test(normalized)) {
    normalized = normalizeFileUrlToLocalPath(normalized);
  }

  normalized = normalized.replace(/\\/g, '/');

  // 相对路径（例如 uploads/xxx.png）默认按 wence_data/project 解析
  if (!isLikelyAbsolutePath(normalized) && !/^data:image\//i.test(normalized)) {
    const projectDir = getProjectDataDirFromTempDir();
    if (projectDir) {
      normalized = `${projectDir}/${normalized.replace(/^\.?\//, '')}`;
    }
  }

  return normalized;
}

function normalizeImageSizeByMaxWidth(img, maxWidth) {
  const normalized = {};
  const width = parsePositiveNumber(img && img.width);
  const height = parsePositiveNumber(img && img.height);
  const hasWidth = width !== null;
  const hasHeight = height !== null;
  const safeMaxWidth = Number.isFinite(maxWidth) && maxWidth > 0 ? maxWidth : 425;

  if (!hasWidth && !hasHeight) {
    return normalized;
  }

  if (hasWidth && width > safeMaxWidth) {
    const ratio = safeMaxWidth / width;
    normalized.width = safeMaxWidth;
    if (hasHeight) {
      normalized.height = Math.max(1, Math.round(height * ratio));
    }
    return normalized;
  }

  if (hasWidth) {
    normalized.width = width;
  }
  if (hasHeight) {
    normalized.height = height;
  }

  return normalized;
}

function resolveTargetImageSize(img, nativeWidth, nativeHeight, maxWidth) {
  const width = parsePositiveNumber(img && img.width);
  const height = parsePositiveNumber(img && img.height);
  const nWidth = parsePositiveNumber(nativeWidth);
  const nHeight = parsePositiveNumber(nativeHeight);

  // 未显式传尺寸：使用图片本身长宽
  if (width === null && height === null) {
    return {};
  }

  let targetWidth = width;
  let targetHeight = height;
  if (targetWidth !== null && targetHeight === null && nWidth !== null && nHeight !== null) {
    targetHeight = Math.max(1, Math.round((nHeight * targetWidth) / nWidth));
  } else if (targetHeight !== null && targetWidth === null && nWidth !== null && nHeight !== null) {
    targetWidth = Math.max(1, Math.round((nWidth * targetHeight) / nHeight));
  }

  return normalizeImageSizeByMaxWidth({ width: targetWidth, height: targetHeight }, maxWidth);
}

function getImageParagraphStyle(img, styles) {
  const pStyle = resolveStyle(styles, img && img.pStyle, DEFAULT_IMAGE_PSTYLE);
  const normalized = Array.isArray(pStyle) ? [...pStyle] : [...DEFAULT_IMAGE_PSTYLE];

  normalized[PSTYLE.ALIGNMENT] = normalized[PSTYLE.ALIGNMENT] || 'center';
  normalized[PSTYLE.INDENT_LEFT] = Number(normalized[PSTYLE.INDENT_LEFT]) || 0;
  normalized[PSTYLE.INDENT_RIGHT] = Number(normalized[PSTYLE.INDENT_RIGHT]) || 0;
  normalized[PSTYLE.INDENT_FIRST_LINE] = Number(normalized[PSTYLE.INDENT_FIRST_LINE]) || 0;
  normalized[PSTYLE.SPACE_BEFORE] = Number(normalized[PSTYLE.SPACE_BEFORE]) || 0;
  normalized[PSTYLE.SPACE_AFTER] = Number(normalized[PSTYLE.SPACE_AFTER]) || 0;

  return normalized;
}

// WPS can return wdUndefined or no value for a mixed font property.
function readFontFlag(value) {
  if (value === true || value === -1 || value === 1) return true;
  if (value === false || value === 0) return false;
  return null;
}

// Keep native formula contents out of ordinary text runs.
function readParagraphRuns(doc, range, formulas, inlineImages = [], inCell = false) {
  const chars = range.Characters;
  if (!chars?.Count) return readLightweightParagraphRuns(doc, range, formulas);

  const runs = [];
  let formulaIndex = 0;
  let currentRun = null;
  let lastFormat = null;
  const flushText = () => {
    if (inCell && currentRun) currentRun.text = cleanCellText(currentRun.text);
    if (currentRun?.text) runs.push(currentRun);
    currentRun = null;
    lastFormat = null;
  };

  for (let index = 1; index <= chars.Count; index++) {
    const char = chars.Item(index);
    const position = char.Start;
    while (formulaIndex < formulas.length && formulas[formulaIndex].start <= position) {
      flushText();
      runs.push(formulas[formulaIndex++].run);
    }
    if (formulaIndex > 0 && position < formulas[formulaIndex - 1].end) continue;

    const text = char.Text || '';
    if (!text || /^[\r\n\f\u0007]+$/.test(text)) continue;
    if (isCharacterInsideInlineImage(char, inlineImages)) {
      flushText();
      continue;
    }

    const font = char.Font;
    let highlight = null;
    try {
      highlight = char.HighlightColorIndex ?? font.HighlightColorIndex ?? null;
    } catch (error) {
      try { highlight = font.HighlightColorIndex ?? null; } catch (fallbackError) {}
    }
    const { Name, Size, Bold, Italic, Color, Underline, UnderlineColor, StrikeThrough, Superscript, Subscript } = font;
    const format = [
      Name, Size, Bold, Italic, Color, Underline, UnderlineColor, highlight, StrikeThrough, Superscript, Subscript
    ].join('|');
    if (format === lastFormat && currentRun) {
      currentRun.text += text;
      continue;
    }
    flushText();
    lastFormat = format;
    currentRun = {
      text,
      rStyle: makeRStyle(
        Name || '', Size > 0 && Size < 9999999 ? Size : null,
        readFontFlag(Bold),
        readFontFlag(Italic),
        Underline === 9999999 ? null : Underline ?? null,
        getRGBColor(UnderlineColor),
        Color == null || Color === 9999999 ? null : getRGBColor(Color),
        highlight === 9999999 ? null : highlight,
        readFontFlag(StrikeThrough),
        readFontFlag(Superscript),
        readFontFlag(Subscript)
      )
    };
  }

  flushText();
  for (const formula of formulas.slice(formulaIndex)) runs.push(formula.run);
  return runs;
}

function readLightweightParagraphRuns(doc, range, formulas = readFormulaRanges(range)) {
  const runs = [];
  const appendText = (value) => {
    const text = cleanText(value);
    if (text) runs.push({ text, rStyle: '' });
  };
  if (!formulas.length) {
    appendText(range.Text || '');
    return runs;
  }

  let position = range.Start;
  for (const { start, end, run } of formulas) {
    if (start > position) appendText(doc.Range(position, start).Text || '');
    runs.push(run);
    position = end;
  }
  if (range.End > position) appendText(doc.Range(position, range.End).Text || '');
  return runs;
}

// ============== 图片处理 ==============

function getImageExportTempDir() {
  let dir = '';

  try {
    if (typeof window.__WENCE_TEMP_DIR__ === 'string' && window.__WENCE_TEMP_DIR__.trim()) {
      dir = window.__WENCE_TEMP_DIR__.trim();
    }
  } catch (e) {}

  if (!dir) {
    try {
      const cached = localStorage.getItem('wence_temp_dir');
      if (cached && cached.trim()) {
        dir = cached.trim();
      }
    } catch (e) {}
  }

  if (!dir) {
    dir = globalThis.window?.Application?.Options?.DefaultFilePath?.(2) || '/tmp';
  }

  let normalized = dir.replace(/\\/g, '/').replace(/[\/]+$/, '');

  // 兼容历史缓存目录：wence_data/temp -> wence_data/project/temp
  if (normalized.includes('/wence_data/temp')) {
    normalized = normalized.replace('/wence_data/temp', '/wence_data/project/temp');
    try {
      window.__WENCE_TEMP_DIR__ = normalized;
    } catch (e) {}
    try {
      localStorage.setItem('wence_temp_dir', normalized);
    } catch (e) {}
  }

  return normalized;
}

/**
 * 导出图片到临时文件
 * @param {Object} shape - InlineShape 或 Shape 对象
 * @returns {Object} - {url, saved}
 */
function exportImageToTemp(shape) {
  // SaveAsPicture operates on the shape itself. Keep the user's selection and clipboard intact.
  try {
    if (shape.SaveAsPicture) {
      const filename = `wps_img_${Date.now()}_${Math.random().toString(36).slice(2)}.png`;
      const tempPath = `${getImageExportTempDir()}/${filename}`;
      if (shape.SaveAsPicture(tempPath) !== false) return { url: tempPath, saved: true };
    }
  } catch (e) {
    console.log('SaveAsPicture 不可用:', e);
  }
  try {
    const url = shape.LinkFormat?.SourceFullName;
    if (url) return { url, saved: false };
  } catch (e) {}
  return { saved: false };
}

// ============== 解析函数 ==============

/**
 * 解析表格单元格内的复杂段落格式
 * @param {Object} cellRange - 单元格 Range 对象
 * @param {Object} doc - 文档对象
 * @returns {Array} - 段落数组
 */
function parseCellParagraphs(cellRange, doc) {
  const paragraphs = [];
  try {
    const cellParas = cellRange.Paragraphs;
    if (cellParas && cellParas.Count > 0) {
      for (let p = 1; p <= cellParas.Count; p++) {
        const para = cellParas.Item(p);
        const paraRange = para.Range;
        const paraText = cleanText(paraRange.Text);
        const formulas = readFormulaRanges(paraRange);
        const paraID = getParagraphParaID(para);

        if (paraID === null) {
          continue;
        }

        const paraData = {
          paraID,
          pStyle: [
            getAlignmentName(para.Format.Alignment),
            para.Format.LineSpacing || 0,
            para.Format.LeftIndent || 0,
            para.Format.RightIndent || 0,
            para.Format.FirstLineIndent || 0,
            para.Format.SpaceBefore || 0,
            para.Format.SpaceAfter || 0,
            '',
            para.Format.LineSpacingRule || 0
          ],
          runs: []
        };

        // 空单元格仍然有真实的段落对象和 paraID。保留这个空段落，
        // 这样 agent 可以通过 edit_document(paraID, runs) 写入内容，
        // 也不会因为缺少 runs 而把单元格误判为不存在。
        if (!paraText && !formulas.length) {
          paragraphs.push(paraData);
          continue;
        }

        try {
          paraData.runs = readParagraphRuns(doc, paraRange, formulas, [], true);
        } catch (error) {
          paraData.runs = readLightweightParagraphRuns(doc, paraRange, formulas);
        }

        if (paraData.runs.length > 0) {
          paragraphs.push(paraData);
        }
      }
    }
  } catch (e) {
    console.log('解析单元格段落出错:', e);
  }
  return paragraphs;
}

/**
 * 解析表格（含合并单元格检测）
 * @param {Object} table - WPS Table 对象
 * @returns {Object} - 表格数据
 */
function parseTable(table, doc) {
  const tableRange = table.Range;
  const tableData = {
    rows: table.Rows.Count,
    columns: table.Columns.Count,
    cells: [],
    tStyle: [getTableAlignmentName(table.Rows.Alignment)]  // 表格样式数组
  };

  Object.assign(tableData, getParagraphPageRange(doc, tableRange));
  try {
    const paragraphs = tableRange.Paragraphs;
    const paraID = getParagraphParaID(paragraphs.Item(1));
    const endParaID = getParagraphParaID(paragraphs.Item(paragraphs.Count));
    if (paraID !== null) {
      tableData.paraID = paraID;
    }
    if (endParaID !== null) {
      tableData.endParaID = endParaID;
    }
  } catch (e) {}

  // 捕获列宽
  try {
    const columnWidths = [];
    for (let c = 1; c <= table.Columns.Count; c++) {
      try {
        columnWidths.push(table.Columns.Item(c).Width);
      } catch (e) {
        columnWidths.push(0);
      }
    }
    if (columnWidths.some(w => w > 0)) {
      tableData.columnWidths = columnWidths;
    }
  } catch (e) {}

  // 捕获行高
  try {
    const rowHeights = [];
    const rowHeightRules = [];
    for (let r = 1; r <= table.Rows.Count; r++) {
      try {
        const row = table.Rows.Item(r);
        const height = Number(row.Height);
        rowHeights.push(Number.isFinite(height) && height >= 0 && height < 9999999 ? height : 0);
        rowHeightRules.push([0, 1, 2].includes(row.HeightRule) ? row.HeightRule : 0);
      } catch (e) {
        rowHeights.push(0);
        rowHeightRules.push(0);
      }
    }
    if (rowHeights.some(h => h > 0)) {
      tableData.rowHeights = rowHeights;
      tableData.rowHeightRules = rowHeightRules;
    }
  } catch (e) {}

  // 第一阶段：收集原始单元格
  const rawCells = [];
  for (let row = 1; row <= table.Rows.Count; row++) {
    const rowData = [];
    for (let col = 1; col <= table.Columns.Count; col++) {
      try {
        const cell = table.Cell(row, col);
        const cellRange = cell.Range;
        const paragraphs = parseCellParagraphs(cellRange, null);

        rowData.push({
          paragraphs: paragraphs.length > 0 ? paragraphs : undefined,
          cStyle: makeCStyle(
            1, 1,
            getAlignmentName(cellRange.ParagraphFormat.Alignment),
            getCellVerticalAlignmentName(cell.VerticalAlignment)
          ),
          exists: true
        });
      } catch (e) {
        rowData.push({ exists: false });
      }
    }
    rawCells.push(rowData);
  }

  // 第二阶段：分析合并，计算 rowSpan 和 colSpan
  for (let row = 0; row < rawCells.length; row++) {
    const rowData = [];
    for (let col = 0; col < rawCells[row].length; col++) {
      const rawCell = rawCells[row][col];

      if (!rawCell.exists) {
        rowData.push({ rowSpan: 0, colSpan: 0 });
        continue;
      }

      // 计算 colSpan
      let colSpan = 1;
      for (let c = col + 1; c < rawCells[row].length; c++) {
        if (!rawCells[row][c].exists) {
          colSpan++;
        } else {
          break;
        }
      }

      // 计算 rowSpan
      let rowSpan = 1;
      for (let r = row + 1; r < rawCells.length; r++) {
        let allNotExist = true;
        for (let c = col; c < col + colSpan && c < rawCells[r].length; c++) {
          if (rawCells[r][c].exists) {
            allNotExist = false;
            break;
          }
        }
        if (allNotExist && !rawCells[r][col].exists) {
          rowSpan++;
        } else {
          break;
        }
      }

      const cStyle = rawCell.cStyle || DEFAULT_CSTYLE;
      rowData.push({
        paragraphs: rawCell.paragraphs,
        cStyle: makeCStyle(
          rowSpan,
          colSpan,
          cStyle[CSTYLE.ALIGNMENT] || 'left',
          cStyle[CSTYLE.VERTICAL_ALIGNMENT] || 'center'
        )
      });
    }
    tableData.cells.push(rowData);
  }

  return tableData;
}

/**
 * 通过二分查找确定表格 endParaIndex：
 * 在排序数组 paraStartsSorted 中，找到第一个 >= tableRangeEnd 的段落索引 - 1
 * @param {number[]} paraStartsSorted - 所有段落 Range.Start 的排序数组
 * @param {number} tableRangeEnd - 表格 Range.End
 * @param {number} totalParaCount - 文档总段落数
 * @returns {number} - 表格占用的最后一个段落索引（0-based）
 */
function _findEndParaIndex(paraStartsSorted, tableRangeEnd, totalParaCount) {
  let lo = 0, hi = paraStartsSorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (paraStartsSorted[mid] < tableRangeEnd) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  // lo 是第一个 >= tableRangeEnd 的索引，表格最后一个段落是 lo - 1
  return lo > 0 ? lo - 1 : 0;
}

/**
 * 解析 Word 文档内容为 JSON
 * @param {Object} [range] - WPS Range 对象，省略时使用当前选区
 * @param {number} [startParaIndex] - 可选，起始全文段落索引（0-based），
 *   传入后走快速路径：O(k) 仅解析指定范围段落，忽略 range 参数
 * @param {number} [endParaIndex] - 可选，结束全文段落索引（0-based，含），
 *   省略时默认等于 startParaIndex（即只解析单段）；-1 表示解析到文档末尾
 * @param {Object} [docOverride] - 可选，指定文档对象，默认为 ActiveDocument
 * @param {number|null} [startParaID] - 可选，起始段落 paraID；存在时优先按 paraID 范围解析
 * @param {number|null} [endParaID] - 可选，结束段落 paraID；省略时默认等于 startParaID
 * @returns {Object} - JSON 数据或错误对象
 */
function parseDocxToJSON(range, startParaIndex, endParaIndex, docOverride, startParaID = null, endParaID = null) {
  try {
    // ========== 快速路径：按 paraID 范围解析（优先级高于 paraIndex） ==========
    if (startParaID !== undefined && startParaID !== null) {
      const doc = docOverride || window.Application?.ActiveDocument;
      if (!doc) {
        return { error: '没有打开的文档' };
      }

      if (endParaID === undefined || endParaID === null) {
        endParaID = startParaID;
      }

      let startIndexByID = -1;
      let endIndexByID = -1;
      try {
        const paras = doc.Paragraphs;
        for (let i = 1; i <= paras.Count; i++) {
          const para = paras.Item(i);
          const pid = getParagraphParaID(para);
          if (pid === startParaID && startIndexByID === -1) {
            startIndexByID = i - 1;
          }
          if (pid === endParaID) {
            endIndexByID = i - 1;
          }
        }
      } catch (e) {
        return { error: '按段落ID定位失败: ' + e.message };
      }

      if (startIndexByID < 0) {
        return { error: `startParaID ${startParaID} 未找到` };
      }
      if (endIndexByID < 0) {
        return { error: `endParaID ${endParaID} 未找到` };
      }
      if (endIndexByID < startIndexByID) {
        return { error: `endParaID ${endParaID} 早于 startParaID ${startParaID}` };
      }

      return parseDocxToJSON(null, startIndexByID, endIndexByID, doc, null, null);
    }

    // ========== 快速路径：按 paraIndex 范围解析 ==========
    if (startParaIndex !== undefined && startParaIndex !== null) {
      if (endParaIndex === undefined || endParaIndex === null) {
        endParaIndex = startParaIndex;
      }

      const doc = docOverride || window.Application?.ActiveDocument;
      if (!doc) {
        return { error: '没有打开的文档' };
      }

      const totalParas = doc.Paragraphs.Count;

      // endParaIndex === -1 表示解析到文档末尾
      if (endParaIndex === -1) {
        endParaIndex = totalParas - 1;
      }

      // 超过文档总段落数时，自动截断到最后一个段落
      if (endParaIndex >= totalParas) {
        endParaIndex = totalParas - 1;
      }

      if (startParaIndex < 0 || startParaIndex >= totalParas) {
        return { error: `startParaIndex ${startParaIndex} 超出范围，文档共 ${totalParas} 段` };
      }
      if (endParaIndex < startParaIndex) {
        return { error: `endParaIndex ${endParaIndex} 无效（startParaIndex=${startParaIndex}，文档共 ${totalParas} 段）` };
      }

      // 收集表格范围用于排除表格内段落，并记录表格对象以便后续解析
      const tableRanges = [];
      const tableObjects = [];  // 保存需要解析的表格对象
      try {
        const tables = doc.Content.Tables;
        if (tables && tables.Count > 0) {
          for (let t = 1; t <= tables.Count; t++) {
            const tableObj = tables.Item(t);
            const tr = tableObj.Range;
            tableRanges.push({ start: tr.Start, end: tr.End });
            tableObjects.push({ table: tableObj, rangeStart: tr.Start, rangeEnd: tr.End });
          }
        }
      } catch (e) {}

      // 构建 paraStart → 全文段落索引 的映射（用于表格 paraIndex / endParaIndex）
      const paraStartToIndex = new Map();
      const paraStartsSorted = []; // 排序数组用于二分查找 endParaIndex
      const allParas = doc.Paragraphs;
      for (let pi = 1; pi <= allParas.Count; pi++) {
        const ps = allParas.Item(pi).Range.Start;
        paraStartToIndex.set(ps, pi - 1);
        paraStartsSorted.push(ps);
      }

      const result = { paragraphs: [], tables: [] };

      // 解析范围内的段落起止位置
      const rangeStart = doc.Paragraphs.Item(startParaIndex + 1).Range.Start;
      const rangeEnd = doc.Paragraphs.Item(endParaIndex + 1).Range.End;
      const requestedRange = doc.Range(rangeStart, rangeEnd);

      // 解析范围内的表格（表格起始位置落在请求范围内）
      const parsedTableRanges = new Set();
      for (const tObj of tableObjects) {
        if (tObj.rangeStart >= rangeStart && tObj.rangeEnd <= rangeEnd) {
          try {
            const tableData = parseTable(tObj.table, doc);
            tableData.paraIndex = paraStartToIndex.get(tObj.rangeStart) ?? -1;
            // 计算 endParaIndex：找到表格 Range.End 之后第一个段落的索引 - 1
            tableData.endParaIndex = _findEndParaIndex(paraStartsSorted, tObj.rangeEnd, allParas.Count);
            result.tables.push(tableData);
            parsedTableRanges.add(tObj.rangeStart);
          } catch (e) {}
        }
      }

      // 解析段落范围内的嵌入式图片
      function getInlineShapesInRange(paraRange) {
        const shapes = [];
        try {
          const inlineShapes = paraRange.InlineShapes;
          if (inlineShapes && inlineShapes.Count > 0) {
            for (let i = 1; i <= inlineShapes.Count; i++) {
              try {
                const shape = inlineShapes.Item(i);
                if (shape.Type === 3 || shape.Type === 1) {
                  shapes.push(shape);
                }
              } catch (e) {}
            }
          }
        } catch (e) {}
        return shapes;
      }

      // 解析段落范围内的浮动图片
      function getFloatingShapesInRange(paraRange) {
        const shapes = [];
        try {
          const shapes2 = paraRange.ShapeRange;
          if (shapes2 && shapes2.Count > 0) {
            for (let i = 1; i <= shapes2.Count; i++) {
              try {
                const shape = shapes2.Item(i);
                if ([13, 75, 3, 1].includes(shape.Type)) {
                  shapes.push(shape);
                }
              } catch (e) {}
            }
          }
        } catch (e) {}
        return shapes;
      }

      // 解析范围内的图片并收集到临时数组
      const inlineImages = [];
      const floatingImages = [];
      try {
        const allInlineShapes = requestedRange.InlineShapes;
        if (allInlineShapes && allInlineShapes.Count > 0) {
          for (let i = 1; i <= allInlineShapes.Count; i++) {
            try {
              const shape = allInlineShapes.Item(i);
              if (shape.Type === 3 || shape.Type === 1) {
                const imageInfo = exportImageToTemp(shape);
                inlineImages.push({
                  shape,
                  width: shape.Width || 100,
                  height: shape.Height || 100,
                  altText: shape.AlternativeText || '',
                  rangeStart: shape.Range ? shape.Range.Start : 0,
                  rangeEnd: shape.Range ? shape.Range.End : 0,
                  ...imageInfo
                });
              }
            } catch (e) {}
          }
        }
      } catch (e) {}
      try {
        const allShapes = requestedRange.ShapeRange;
        if (allShapes && allShapes.Count > 0) {
          for (let i = 1; i <= allShapes.Count; i++) {
            try {
              const shape = allShapes.Item(i);
              if ([13, 75, 3, 1].includes(shape.Type)) {
                const imageInfo = exportImageToTemp(shape);
                let anchorStart = 0;
                try {
                  anchorStart = shape.Anchor ? shape.Anchor.Start : 0;
                } catch (e) {
                  anchorStart = shape.Range ? shape.Range.Start : 0;
                }
                floatingImages.push({
                  shape,
                  type: 'floating',
                  width: shape.Width || 100,
                  height: shape.Height || 100,
                  left: shape.Left || 0,
                  top: shape.Top || 0,
                  wrapType: getWrapTypeName(shape.WrapFormat ? shape.WrapFormat.Type : 0),
                  altText: shape.AlternativeText || '',
                  anchorStart,
                  ...imageInfo
                });
              }
            } catch (e) {}
          }
        }
      } catch (e) {}

      for (let idx = startParaIndex; idx <= endParaIndex; idx++) {
        const para = doc.Paragraphs.Item(idx + 1); // WPS 1-based
        const paraRange = para.Range;
        const paraStart = paraRange.Start;
        const paraEnd = paraRange.End;
        const paraID = getParagraphParaID(para);

        // 跳过表格内段落
        let inTable = false;
        for (const tr of tableRanges) {
          if (parsedTableRanges.has(tr.start) && paraStart >= tr.start && paraEnd <= tr.end) {
            inTable = true;
            break;
          }
        }
        if (inTable) {
          continue;
        }

        // 收集落在此段落范围内的图片
        const paraInlineImages = [];
        for (let i = inlineImages.length - 1; i >= 0; i--) {
          const img = inlineImages[i];
          if (img.rangeStart >= paraStart && img.rangeEnd <= paraEnd) {
            paraInlineImages.push(inlineImages.splice(i, 1)[0]);
          }
        }
        const paraFloatingImages = [];
        for (let i = floatingImages.length - 1; i >= 0; i--) {
          const img = floatingImages[i];
          if (img.anchorStart >= paraStart && img.anchorStart < paraEnd) {
            paraFloatingImages.push(floatingImages.splice(i, 1)[0]);
          }
        }

        const paraText = cleanText(paraRange.Text || '');
        const formulas = readFormulaRanges(paraRange);

        // 空段落但有图片
        if (!formulas.length && (!paraText || paraText.match(/^[\r\n\f\u0007]*$/)) && (paraInlineImages.length > 0 || paraFloatingImages.length > 0)) {
          result.paragraphs.push({
            pStyle: readParagraphPStyle(para),
            runs: [],
            paraIndex: idx,
            paraID,
            ...getParagraphPageRange(doc, paraRange)
          });
        }

        // 如果是空段落且没有图片
        if (!formulas.length && (!paraText || paraText.match(/^[\r\n\f\u0007]*$/))) {
          if (paraInlineImages.length === 0 && paraFloatingImages.length === 0) {
            result.paragraphs.push({
              pStyle: readParagraphPStyle(para),
              runs: [],
              paraIndex: idx,
              paraID,
              ...getParagraphPageRange(doc, paraRange)
            });
          }
          continue;
        }

        const paragraphData = {
          pStyle: readParagraphPStyle(para),
          runs: [],
          paraIndex: idx,
          paraID,
          ...getParagraphPageRange(doc, paraRange)
        };

        paragraphData.runs = readParagraphRuns(doc, paraRange, formulas, paraInlineImages);

        // 在段落末尾添加 inline 图片 runs
        for (const img of paraInlineImages) {
          paragraphData.runs.push(makeInlineImageRun(img));
        }
        for (const img of paraFloatingImages) {
          paragraphData.runs.push({
            type: img.type,
            width: img.width,
            height: img.height,
            left: img.left,
            top: img.top,
            wrapType: img.wrapType,
            altText: img.altText,
            url: img.url
          });
        }

        if (paragraphData.runs.length > 0) {
          result.paragraphs.push(paragraphData);
        }
      }

      // 将剩余未分配的图片作为独立段落添加（理论上不应该发生）
      for (const img of inlineImages) {
        result.paragraphs.push({
          pStyle: DEFAULT_IMAGE_PSTYLE,
          runs: [makeInlineImageRun(img)],
          paraIndex: -1,
          paraID: null
        });
      }
      for (const img of floatingImages) {
        result.paragraphs.push({
          pStyle: DEFAULT_IMAGE_PSTYLE,
          runs: [{
            type: img.type,
            width: img.width,
            height: img.height,
            left: img.left,
            top: img.top,
            wrapType: img.wrapType,
            altText: img.altText,
            url: img.url
          }],
          paraIndex: -1,
          paraID: null
        });
      }

      return orderReadDocumentBlocks(deduplicateStyles(result));
    }

    // ========== 常规路径：解析 Range 或选区 ==========
    if (!range) {
      const selection = window.Application.Selection;
      if (!selection) {
        return { error: '没有选中内容' };
      }
      range = selection.Range;
      if (!range) {
        return { error: '无法获取选中范围' };
      }
    }

    const result = {
      paragraphs: [],
      tables: []
    };

    // 解析域代码（检测目录等）
    try {
      const fields = range.Fields;
      if (fields && fields.Count > 0) {
        for (let i = 1; i <= fields.Count; i++) {
          const field = fields.Item(i);
          const fieldCode = field.Code.Text || '';
          const fieldType = field.Type;

          if (fieldType === 13 || fieldCode.toUpperCase().includes('TOC')) {
            result.hasTOC = true;
            result.tocFieldCode = fieldCode.trim();
          }
        }
      }
    } catch (e) {}

    // 构建 paraStart → 全文段落索引 的映射（O(n) 一次构建，后续 O(1) 查找）
    const doc = docOverride || window.Application?.ActiveDocument;
    const paraStartToIndex = new Map();
    const paraStartsSorted = []; // 排序数组用于二分查找 endParaIndex
    let totalParaCount = 0;
    if (doc) {
      const allParas = doc.Paragraphs;
      totalParaCount = allParas.Count;
      for (let pi = 1; pi <= totalParaCount; pi++) {
        const ps = allParas.Item(pi).Range.Start;
        paraStartToIndex.set(ps, pi - 1); // 0-based
        paraStartsSorted.push(ps);
      }
    }

    // 解析表格，记录位置范围
    const tables = range.Tables;
    const tableRanges = [];
    if (tables && tables.Count > 0) {
      for (let i = 1; i <= tables.Count; i++) {
        const table = tables.Item(i);
        const tableRange = table.Range;
        tableRanges.push({ start: tableRange.Start, end: tableRange.End });
        const tableData = parseTable(table, doc);
        tableData.paraIndex = paraStartToIndex.get(tableRange.Start) ?? -1;
        tableData.endParaIndex = _findEndParaIndex(paraStartsSorted, tableRange.End, totalParaCount);
        result.tables.push(tableData);
      }
    }

    // 收集所有图片到临时数组
    const inlineImages = [];
    const floatingImages = [];
    try {
      const inlineShapes = range.InlineShapes;
      if (inlineShapes && inlineShapes.Count > 0) {
        for (let i = 1; i <= inlineShapes.Count; i++) {
          try {
            const shape = inlineShapes.Item(i);
            if (shape.Type === 3 || shape.Type === 1) {
              const imageInfo = exportImageToTemp(shape);
              inlineImages.push({
                shape,
                width: shape.Width || 100,
                height: shape.Height || 100,
                altText: shape.AlternativeText || '',
                rangeStart: shape.Range ? shape.Range.Start : 0,
                rangeEnd: shape.Range ? shape.Range.End : 0,
                ...imageInfo
              });
            }
          } catch (e) {}
        }
      }
    } catch (e) {}
    try {
      const shapes = range.ShapeRange;
      if (shapes && shapes.Count > 0) {
        for (let i = 1; i <= shapes.Count; i++) {
          try {
            const shape = shapes.Item(i);
            if ([13, 75, 3, 1].includes(shape.Type)) {
              const imageInfo = exportImageToTemp(shape);
              let anchorStart = 0;
              try {
                anchorStart = shape.Anchor ? shape.Anchor.Start : 0;
              } catch (e) {
                anchorStart = shape.Range ? shape.Range.Start : 0;
              }
              floatingImages.push({
                shape,
                type: 'floating',
                width: shape.Width || 100,
                height: shape.Height || 100,
                left: shape.Left || 0,
                top: shape.Top || 0,
                wrapType: getWrapTypeName(shape.WrapFormat ? shape.WrapFormat.Type : 0),
                altText: shape.AlternativeText || '',
                anchorStart,
                ...imageInfo
              });
            }
          } catch (e) {}
        }
      }
    } catch (e) {}

    // 解析段落（排除表格内的）
    const paragraphs = range.Paragraphs;
    if (paragraphs && paragraphs.Count > 0) {

      for (let i = 1; i <= paragraphs.Count; i++) {
        const para = paragraphs.Item(i);
        const paraRange = para.Range;
        const paraStart = paraRange.Start;
        const paraEnd = paraRange.End;
        const paraID = getParagraphParaID(para);

        // // ====== DEBUG: 输出段落的各种属性 ======
        // try {
        //   const paraFormat = para.Format;
        //   let styleName = '', styleNameLocal = '', styleType = '';
        //   try {
        //     styleName = para.Style?.Name || '';
        //     styleNameLocal = para.Style?.NameLocal || '';
        //     styleType = para.Style?.Type;
        //   } catch (e) {}

        //   const globalParagraphIndex = paraStartToIndex.has(paraStart) ? paraStartToIndex.get(paraStart) : '未找到';

        //   console.log(`===== 段落 [范围内第${i}个] =====`);
        //   console.log(`  全文段落索引: ${globalParagraphIndex}`);
        //   console.log(`  Range.Start: ${paraStart}, Range.End: ${paraEnd}, 长度: ${paraEnd - paraStart}`);
        //   console.log(`  文本预览: "${(para.Range.Text || '').substring(0, 80).replace(/[\r\n]/g, '\\n')}"`);
        //   console.log(`  Style.Name: "${styleName}", Style.NameLocal: "${styleNameLocal}", Style.Type: ${styleType}`);
        //   console.log(`  Format.Alignment: ${paraFormat.Alignment}`);
        //   console.log(`  Format.LineSpacing: ${paraFormat.LineSpacing}, LineSpacingRule: ${paraFormat.LineSpacingRule}`);
        //   console.log(`  Format.LeftIndent: ${paraFormat.LeftIndent}, RightIndent: ${paraFormat.RightIndent}, FirstLineIndent: ${paraFormat.FirstLineIndent}`);
        //   console.log(`  Format.SpaceBefore: ${paraFormat.SpaceBefore}, SpaceAfter: ${paraFormat.SpaceAfter}`);
        //   console.log(`  Format.OutlineLevel: ${paraFormat.OutlineLevel}`);

        //   // 尝试探测更多属性
        //   try { console.log(`  Format.KeepTogether: ${paraFormat.KeepTogether}`); } catch (e) {}
        //   try { console.log(`  Format.KeepWithNext: ${paraFormat.KeepWithNext}`); } catch (e) {}
        //   try { console.log(`  Format.PageBreakBefore: ${paraFormat.PageBreakBefore}`); } catch (e) {}
        //   try { console.log(`  Format.WidowControl: ${paraFormat.WidowControl}`); } catch (e) {}
        //   try { console.log(`  Format.CharacterUnitFirstLineIndent: ${paraFormat.CharacterUnitFirstLineIndent}`); } catch (e) {}
        //   try { console.log(`  Format.CharacterUnitLeftIndent: ${paraFormat.CharacterUnitLeftIndent}`); } catch (e) {}
        //   try { console.log(`  Format.CharacterUnitRightIndent: ${paraFormat.CharacterUnitRightIndent}`); } catch (e) {}
        //   try { console.log(`  Format.LineUnitBefore: ${paraFormat.LineUnitBefore}`); } catch (e) {}
        //   try { console.log(`  Format.LineUnitAfter: ${paraFormat.LineUnitAfter}`); } catch (e) {}
        //   try { console.log(`  Format.Borders: ${paraFormat.Borders}`); } catch (e) {}
        //   try { console.log(`  Format.Shading.BackgroundPatternColor: ${paraFormat.Shading?.BackgroundPatternColor}`); } catch (e) {}
        //   try { console.log(`  Format.TabStops.Count: ${paraFormat.TabStops?.Count}`); } catch (e) {}

        //   // 段落级别额外属性
        //   try { console.log(`  para.ID: ${para.ID}`); } catch (e) {}
        //   try { console.log(`  para.ParaID: ${para.ParaID}`); } catch (e) {}

        //   // Range 上的额外属性
        //   try { console.log(`  Range.ListFormat.ListType: ${paraRange.ListFormat?.ListType}`); } catch (e) {}
        //   try { console.log(`  Range.ListFormat.ListLevelNumber: ${paraRange.ListFormat?.ListLevelNumber}`); } catch (e) {}
        //   try { console.log(`  Range.ListFormat.ListString: "${paraRange.ListFormat?.ListString}"`); } catch (e) {}
        //   try { console.log(`  Range.ListFormat.ListValue: ${paraRange.ListFormat?.ListValue}`); } catch (e) {}
        //   try { console.log(`  Range.LanguageID: ${paraRange.LanguageID}`); } catch (e) {}
        //   try { console.log(`  Range.Characters.Count: ${paraRange.Characters?.Count}`); } catch (e) {}
        //   try { console.log(`  Range.Words.Count: ${paraRange.Words?.Count}`); } catch (e) {}
        //   try { console.log(`  Range.Sentences.Count: ${paraRange.Sentences?.Count}`); } catch (e) {}
        //   try { console.log(`  Range.BookmarkID: ${paraRange.BookmarkID}`); } catch (e) {}
        //   try { console.log(`  Range.SectionNumber: ${paraRange.Information(10)}`); } catch (e) {} // wdActiveEndSectionNumber
        //   try { console.log(`  Range.PageNumber: ${paraRange.Information(3)}`); } catch (e) {}  // wdActiveEndPageNumber
        //   try { console.log(`  Range.LineNumber: ${paraRange.Information(5)}`); } catch (e) {}  // wdFirstCharacterLineNumber

        //   console.log(`  ---- END 段落 ${i} ----`);
        // } catch (debugErr) {
        //   console.log(`  [DEBUG ERROR] 段落 ${i}: ${debugErr.message}`);
        // }
        // // // ====== END DEBUG ======

        // 跳过表格内段落
        let inTable = false;
        for (const tr of tableRanges) {
          if (paraStart >= tr.start && paraEnd <= tr.end) {
            inTable = true;
            break;
          }
        }
        if (inTable) {
          continue;
        }

        // 收集落在此段落范围内的图片
        const paraInlineImages = [];
        for (let i = inlineImages.length - 1; i >= 0; i--) {
          const img = inlineImages[i];
          if (img.rangeStart >= paraStart && img.rangeEnd <= paraEnd) {
            paraInlineImages.push(inlineImages.splice(i, 1)[0]);
          }
        }
        const paraFloatingImages = [];
        for (let i = floatingImages.length - 1; i >= 0; i--) {
          const img = floatingImages[i];
          if (img.anchorStart >= paraStart && img.anchorStart < paraEnd) {
            paraFloatingImages.push(floatingImages.splice(i, 1)[0]);
          }
        }

        const paraText = para.Range.Text || '';
        const formulas = readFormulaRanges(paraRange);

        // 空段落但有图片
        if (!formulas.length && (!paraText || paraText.match(/^[\r\n\f\u0007]*$/)) && (paraInlineImages.length > 0 || paraFloatingImages.length > 0)) {
          result.paragraphs.push({
            pStyle: readParagraphPStyle(para),
            runs: [],
            paraIndex: paraStartToIndex.get(paraStart) ?? -1,
            paraID,
            ...getParagraphPageRange(doc, paraRange)
          });
        }

        // 空段落且没有图片
        if (!formulas.length && paraText.match(/^[\r\n\f\u0007]*$/)) {
          if (paraInlineImages.length === 0 && paraFloatingImages.length === 0) {
            result.paragraphs.push({
              pStyle: readParagraphPStyle(para),
              runs: [],
              paraIndex: paraStartToIndex.get(paraStart) ?? -1,
              paraID,
              ...getParagraphPageRange(doc, paraRange)
            });
          }
          continue;
        }

        const paragraphData = {
          // text: cleanText(paraText),
          pStyle: readParagraphPStyle(para),
          runs: [],
          paraIndex: paraStartToIndex.get(paraStart) ?? -1,
          paraID,
          ...getParagraphPageRange(doc, paraRange)
        };

        paragraphData.runs = readParagraphRuns(doc, paraRange, formulas, paraInlineImages);

        // 在段落末尾添加 inline 图片 runs
        for (const img of paraInlineImages) {
          paragraphData.runs.push(makeInlineImageRun(img));
        }
        for (const img of paraFloatingImages) {
          paragraphData.runs.push({
            type: img.type,
            width: img.width,
            height: img.height,
            left: img.left,
            top: img.top,
            wrapType: img.wrapType,
            altText: img.altText,
            url: img.url
          });
        }

        if (paragraphData.runs.length > 0) {
          result.paragraphs.push(paragraphData);
        }
      }
    }

    // 将剩余未分配的图片作为独立段落添加
    for (const img of inlineImages) {
      result.paragraphs.push({
        pStyle: DEFAULT_IMAGE_PSTYLE,
        runs: [makeInlineImageRun(img)],
        paraIndex: -1,
        paraID: null
      });
    }
    for (const img of floatingImages) {
      result.paragraphs.push({
        pStyle: DEFAULT_IMAGE_PSTYLE,
        runs: [{
          type: img.type,
          width: img.width,
          height: img.height,
          left: img.left,
          top: img.top,
          wrapType: img.wrapType,
          altText: img.altText,
          url: img.url
        }],
        paraIndex: -1,
        paraID: null
      });
    }

    return orderReadDocumentBlocks(deduplicateStyles(result));
  } catch (error) {
    return { error: '解析失败: ' + error.message };
  }
}

// ============== 生成函数 ==============

/**
 * 在开始写入前检查图片，避免缺图时先插入文本或拆分单元格。
 */
function prepareImagePath(img) {
  const imagePath = resolveImagePathForInsert(img.url);
  if (!imagePath) throw new Error('图片路径为空，尚未插入');
  if (img.type != null && !['inline', 'floating'].includes(img.type)) {
    throw new Error('不支持的图片类型，尚未插入');
  }
  const fs = globalThis.window?.Application?.FileSystem;
  if (isLikelyAbsolutePath(imagePath) && fs?.existsSync?.(imagePath) === false) {
    throw new Error(`图片文件不存在，尚未插入：${imagePath}`);
  }
  return imagePath;
}

function insertImage(doc, img, imagePath, insertPos, maxWidth) {
  try {
    const range = doc.Range(insertPos, insertPos);
    const inline = doc.InlineShapes.AddPicture(imagePath, false, true, range);
    if (!inline) throw new Error('WPS 未返回图片对象');
    const shape = img.type === 'floating' ? inline.ConvertToShape() : inline;
    const size = resolveTargetImageSize(img, shape.Width, shape.Height, maxWidth);
    if (size.width) shape.Width = size.width;
    if (size.height) shape.Height = size.height;
    if (img.altText) shape.AlternativeText = img.altText;
    if (img.type === 'floating') {
      if (img.left != null) shape.Left = img.left;
      if (img.top != null) shape.Top = img.top;
      if (img.wrapType && shape.WrapFormat) shape.WrapFormat.Type = getWrapTypeValue(img.wrapType);
    }
  } catch (error) {
    throw new Error(`插入图片失败：${error.message || error}`);
  }
}

/**
 * 生成表格
 * @param {Object} doc - 文档对象
 * @param {Object} tableData - 表格数据
 * @param {number} currentPos - 当前位置
 * @returns {number} - 新的位置
 */
function generateTable(doc, tableData, currentPos, styles, formulas = new Map()) {
  const tableRange = doc.Range(currentPos, currentPos);
  const table = doc.Tables.Add(tableRange, tableData.rows, tableData.columns);

  try {
    table.Borders.Enable = true;
  } catch (e) {}

  try {
    table.AutoFitBehavior(0);
    const tStyle = resolveStyle(styles, tableData.tStyle, ['center']);
    table.Rows.Alignment = getTableAlignmentValue(tStyle[0] ?? 'center');
  } catch (e) {}

  // 还原行高
  if (tableData.rowHeights && tableData.rowHeights.length === tableData.rows) {
    for (let r = 0; r < tableData.rows; r++) {
      try {
        const item = tableData.rowHeights[r];
        const height = Array.isArray(item) ? item[0] : item;
        const heightRule = tableData.rowHeightRules?.[r] ?? (Array.isArray(item) ? item[1] : 1);
        if (heightRule === 0 || height > 0) {
          const tableRow = table.Rows.Item(r + 1);
          tableRow.SetHeight(height || 0, heightRule);
        }
      } catch (e) {}
    }
  }

  // 填充内容
  for (let row = 0; row < tableData.cells.length; row++) {
    for (let col = 0; col < tableData.cells[row].length; col++) {
      try {
        const cellData = tableData.cells[row][col];
        const cStyle = resolveStyle(styles, cellData.cStyle, DEFAULT_CSTYLE);
        const rowSpan = cStyle[CSTYLE.ROW_SPAN] || 1;
        const colSpan = cStyle[CSTYLE.COL_SPAN] || 1;
        
        if (!cellData || rowSpan === 0 || colSpan === 0) {
          continue;
        }

        const cell = table.Cell(row + 1, col + 1);
        const cellRange = cell.Range;

        if (cellData.paragraphs && cellData.paragraphs.length > 0) {
          // 阶段1：构建完整文本并记录每个run的偏移量
          let fullText = '';
          const runMetadata = [];  // [{offset, length, rStyle}]
          const paraMetadata = []; // [{pStyle}]

          for (let pi = 0; pi < cellData.paragraphs.length; pi++) {
            const para = cellData.paragraphs[pi];
            if (pi > 0) {
              fullText += '\r';
            } // 段落分隔符

            paraMetadata.push({ pStyle: para.pStyle });

            for (const run of getCellParagraphRuns(para)) {
              const formula = formulas.get(run);
              const runText = formula ? '□' : cleanCellText(run.text || '');
              if (!runText) {
                continue;
              }
              runMetadata.push({
                offset: fullText.length,
                length: runText.length,
                rStyle: run.rStyle,
                formula
              });
              fullText += runText;
            }
          }

          // 阶段2：一次性设置单元格文本（避免默认 \r\u0007 导致多余空段落）
          if (fullText) {
            cellRange.Text = fullText;
            const basePos = cellRange.Start;

            // 阶段3：按偏移量逐个设置run字符格式
            for (const rm of runMetadata) {
              if (rm.formula) continue;
              try {
                const formatRange = doc.Range(basePos + rm.offset, basePos + rm.offset + rm.length);
                const font = formatRange.Font;
                font.Reset();
                const rStyle = resolveStyle(styles, rm.rStyle, DEFAULT_RSTYLE);
                if (rStyle[RSTYLE.FONT_NAME]) {
                  font.Name = rStyle[RSTYLE.FONT_NAME];
                }
                if (rStyle[RSTYLE.FONT_SIZE]) {
                  font.Size = rStyle[RSTYLE.FONT_SIZE];
                }
                font.Bold = rStyle[RSTYLE.BOLD] ? -1 : 0;
                font.Italic = rStyle[RSTYLE.ITALIC] ? -1 : 0;
                if (rStyle[RSTYLE.UNDERLINE]) {
                  font.Underline = rStyle[RSTYLE.UNDERLINE];
                  if (rStyle[RSTYLE.UNDERLINE_COLOR] && rStyle[RSTYLE.UNDERLINE_COLOR] !== '#000000') {
                    font.UnderlineColor = parseRGBColor(rStyle[RSTYLE.UNDERLINE_COLOR]);
                  }
                } else {
                  font.Underline = 0;
                }
                if (rStyle[RSTYLE.COLOR] && rStyle[RSTYLE.COLOR] !== '#000000') {
                  font.Color = parseRGBColor(rStyle[RSTYLE.COLOR]);
                } else {
                  font.Color = 0;
                }
                if (rStyle[RSTYLE.HIGHLIGHT]) {
                  try {
                    formatRange.HighlightColorIndex = rStyle[RSTYLE.HIGHLIGHT];
                  } catch (e) {
                    try {
                      font.HighlightColorIndex = rStyle[RSTYLE.HIGHLIGHT]; 
                    } catch (e2) {}
                  }
                }
                font.StrikeThrough = rStyle[RSTYLE.STRIKETHROUGH] ? -1 : 0;
                font.Superscript = rStyle[RSTYLE.SUPERSCRIPT] ? -1 : 0;
                font.Subscript = rStyle[RSTYLE.SUBSCRIPT] ? -1 : 0;
              } catch (e) {}
            }

            // Replace placeholders from right to left so earlier offsets stay valid.
            for (const { offset, formula } of [...runMetadata].reverse()) {
              if (!formula) continue;
              const end = insertFormula(doc, basePos + offset, formula);
              doc.Range(end, end + 1).Delete();
            }

            // 阶段4：逐段设置段落格式（通过 Paragraphs 集合精确定位）
            try {
              const cellParas = cellRange.Paragraphs;
              for (let pi = 0; pi < paraMetadata.length && pi < cellParas.Count; pi++) {
                const pStyle = resolveStyle(styles, paraMetadata[pi].pStyle, DEFAULT_PSTYLE);
                const pf = cellParas.Item(pi + 1).Format;
                pf.Alignment = getAlignmentValue(pStyle[PSTYLE.ALIGNMENT] || 'left');
                pf.LeftIndent = pStyle[PSTYLE.INDENT_LEFT] || 0;
                pf.RightIndent = pStyle[PSTYLE.INDENT_RIGHT] || 0;
                pf.FirstLineIndent = pStyle[PSTYLE.INDENT_FIRST_LINE] || 0;
                pf.SpaceBefore = pStyle[PSTYLE.SPACE_BEFORE] || 0;
                pf.SpaceAfter = pStyle[PSTYLE.SPACE_AFTER] || 0;

                const lineSpacing = pStyle[PSTYLE.LINE_SPACING] || 0;
                const lineSpacingRule = pStyle[PSTYLE.LINE_SPACING_RULE] || 0;
                if (lineSpacingRule >= 3 && lineSpacing > 0) {
                  pf.LineSpacing = lineSpacing;
                  pf.LineSpacingRule = lineSpacingRule;
                } else if (lineSpacingRule > 0) {
                  pf.LineSpacingRule = lineSpacingRule;
                }
              }
            } catch (e) {}
          }
        } else {
          if (cellData.text) {
            const cleanedText = cleanCellText(cellData.text);
            if (cleanedText) {
              cellRange.Text = cleanedText;
            }
          }

          // 设置字体格式
          const rStyle = resolveStyle(styles, cellData.rStyle, DEFAULT_RSTYLE);
          const font = cellRange.Font;
          font.Reset();
          if (rStyle[RSTYLE.FONT_NAME]) {
            font.Name = rStyle[RSTYLE.FONT_NAME];
          }
          if (rStyle[RSTYLE.FONT_SIZE]) {
            font.Size = rStyle[RSTYLE.FONT_SIZE];
          }
          font.Bold = rStyle[RSTYLE.BOLD] ? -1 : 0;
          font.Italic = rStyle[RSTYLE.ITALIC] ? -1 : 0;

          // 设置段落格式（对齐、行距、缩进、段间距）
          try {
            const pf = cellRange.ParagraphFormat;
            pf.Alignment = getAlignmentValue(cStyle[CSTYLE.ALIGNMENT] ?? 'center');
            pf.LeftIndent = 0;
            pf.RightIndent = 0;
            pf.FirstLineIndent = 0;
            pf.SpaceBefore = 0;
            pf.SpaceAfter = 0;
          } catch (e) {}
        }

        cell.VerticalAlignment = getCellVerticalAlignmentValue(cStyle[CSTYLE.VERTICAL_ALIGNMENT] ?? 'center');
      } catch (e) {
        if (tableData.cells[row][col]?.paragraphs?.some(paragraph =>
          paragraph.runs?.some(run => formulas.has(run))
        )) throw e;
        console.warn(`[generateTable] 写入单元格失败 row=${row + 1}, col=${col + 1}:`, e);
      }
    }
  }

  // Use the supplied grid's total as the preferred width. Apply it after
  // filling cells and while all native grid columns are still addressable.
  const usableWidth = getDocumentUsableWidth(doc);
  const widths = tableData.columnWidths?.length === tableData.columns
    ? tableData.columnWidths.map(parsePositiveNumber)
    : Array(tableData.columns).fill(usableWidth / tableData.columns);
  try {
    table.PreferredWidthType = 3;
    table.PreferredWidth = widths.every(width => width > 0)
      ? widths.reduce((total, width) => total + width, 0)
      : usableWidth;
  } catch (e) {}
  for (const [index, width] of widths.entries()) {
    if (width === null) continue;
    try {
      const column = table.Columns.Item(index + 1);
      column.PreferredWidthType = 3;
      column.PreferredWidth = width;
      column.Width = width;
    } catch (e) {}
  }

  // 收集并执行合并
  const mergeTasks = [];
  for (let row = 0; row < tableData.cells.length; row++) {
    for (let col = 0; col < tableData.cells[row].length; col++) {
      const cellData = tableData.cells[row][col];
      if (cellData && cellData.cStyle) {
        const mergedCStyle = resolveStyle(styles, cellData.cStyle, DEFAULT_CSTYLE);
        const rowSpan = mergedCStyle[CSTYLE.ROW_SPAN] || 1;
        const colSpan = mergedCStyle[CSTYLE.COL_SPAN] || 1;
        if (rowSpan > 1 || colSpan > 1) {
          mergeTasks.push({
            startRow: row + 1,
            startCol: col + 1,
            endRow: Math.min(row + rowSpan, tableData.rows),
            endCol: Math.min(col + colSpan, tableData.columns)
          });
        }
      }
    }
  }

  // 从右下到左上排序
  mergeTasks.sort((a, b) =>
    b.startRow !== a.startRow ? b.startRow - a.startRow : b.startCol - a.startCol
  );

  for (const task of mergeTasks) {
    try {
      table.Cell(task.startRow, task.startCol).Merge(table.Cell(task.endRow, task.endCol));
    } catch (e) {}
  }

  // 返回表格末尾位置（而非 doc.Content.End），避免在文档中间插入表格时
  // currentPos 跳到文档末尾，导致 endPos 覆盖原有内容、撤回时误删后续段落
  return table.Range.End;
}

// Resolve ownership from the anchor paragraph itself, not from its end
// position: the end of a cell's final paragraph can point to the next cell.
function resolveInsertionTableContext(doc, anchorRange) {
  const start = Number(anchorRange.Start);
  const end = Number(anchorRange.End);
  const tables = [];
  const docTables = doc.Content?.Tables ?? doc.Tables;
  for (let i = 1; i <= (docTables?.Count || 0); i++) {
    const table = docTables.Item(i);
    const range = table.Range;
    tables.push({ table, start: Number(range.Start), end: Number(range.End) });
  }
  const containingTables = tables.filter(item => item.start <= start && start < item.end);
  const cells = [];
  const collectCells = (collection) => {
    for (let i = 1; i <= (collection?.Count || 0); i++) {
      try {
        const cell = collection.Item(i);
        const range = cell.Range;
        const cellStart = Number(range.Start);
        const cellEnd = Number(range.End);
        if (cellStart <= start && start < cellEnd && end <= cellEnd) {
          cells.push({ cell, start: cellStart, end: cellEnd });
        }
      } catch (e) {}
    }
  };
  try { collectCells(anchorRange.Cells); } catch (e) {}
  if (!cells.length && containingTables.length) {
    // Some WPS versions do not expose Cells on a paragraph Range. Use the
    // containing table's native cells, never infer a cell from text alone.
    for (const item of containingTables) {
      try { collectCells(item.table.Range.Cells ?? item.table.Cells); } catch (e) {}
    }
  }
  cells.sort((a, b) => (a.end - a.start) - (b.end - b.start));
  containingTables.sort((a, b) => (b.end - b.start) - (a.end - a.start));
  let inTable = containingTables.length > 0 || cells.length > 0;
  try { inTable ||= [true, 1, -1].includes(anchorRange.Information?.(12)); } catch (e) {}
  return { tables, containingTables, cell: cells[0]?.cell ?? null, inTable };
}

function paragraphContentEndBeforeMark(doc, range) {
  const start = Number(range.Start);
  const original = String(range.Text || '');
  if (!/[\r\u0007]$/.test(original)) {
    throw new Error('无法确认目标段落的原生结束符，尚未插入');
  }
  // WPS may expose two text characters (\r\u0007) for one native range
  // position. Determine the actual content boundary from native subranges.
  let end = Math.max(start, Number(range.End) - 1);
  let text = String(doc.Range(start, end).Text || '');
  while (end > start && /[\r\u0007]$/.test(text)) {
    end--;
    text = String(doc.Range(start, end).Text || '');
  }
  if (text !== original.replace(/[\r\u0007]+$/, '')) {
    throw new Error('无法安全定位段落结束符前的插入位置，尚未插入');
  }
  return end;
}

function isParagraphInNativeCell(paragraph, cell) {
  if (!paragraph) return false;
  const range = paragraph.Range;
  const cellRange = cell.Range;
  const start = Number(range.Start);
  const end = Number(range.End);
  const cellStart = Number(cellRange.Start);
  const cellEnd = Number(cellRange.End);
  if (!(start >= cellStart && start < cellEnd && end <= cellEnd)) return false;
  // An outer cell also geometrically contains nested-table cells. Prefer
  // the paragraph's innermost native cell when WPS exposes it.
  try {
    const matches = [];
    const cells = range.Cells;
    for (let i = 1; i <= (cells?.Count || 0); i++) {
      const candidate = cells.Item(i).Range;
      const s = Number(candidate.Start), e = Number(candidate.End);
      if (s <= start && start < e && end <= e) matches.push({ start: s, end: e });
    }
    matches.sort((a, b) => (a.end - a.start) - (b.end - b.start));
    if (matches.length) return matches[0].start === cellStart && matches[0].end === cellEnd;
  } catch (e) {}
  return true;
}

function assertCellInsertionPosition(cell, position, expectedStart = null) {
  if (!cell) return;
  const range = cell.Range;
  const start = Number(range.Start);
  if ((expectedStart !== null && start !== expectedStart) ||
      !Number.isInteger(position) || position < start || position >= Number(range.End)) {
    throw new Error('无法确认插入位置仍位于目标单元格，已停止写入；请重新读取文档核对');
  }
}

/**
 * 从 JSON 数据生成 Word 文档
 * @param {Object} jsonData - JSON 数据
 * @param {Object} doc - 已存在的目标文档对象
 * @param {number|string} insertParaID - 必填。0 表示文档开头；其他值表示在对应 paraID 段落之后插入。
 * @returns {Object} - 成功返回 {success: true, doc, startPos, endPos}，失败返回 {error: string}
 */
function generateDocxFromJSON(jsonData, doc, insertParaID) {
  const imagePaths = new Map();
  let currentPos;
  let rollbackRange;
  let cellInsertionStarted = false;
  try {
    jsonData = normalizeDocumentJsonInput(jsonData);

    if (!jsonData || !Array.isArray(jsonData.paragraphs)) {
      return { error: 'JSON数据格式不正确' };
    }
    if (Array.isArray(jsonData.tables) && jsonData.tables.length > 0) {
      return { error: '顶层 tables 已停用，请将表格块放入 paragraphs 数组的目标位置' };
    }

    const insertAtDocumentStart = isDocumentStartInsertParaID(insertParaID);
    const insertScope = jsonData.insertScope ?? 'after_paragraph';
    if (!['after_paragraph', 'after_table'].includes(insertScope)) {
      return { error: 'insertScope 必须为 after_paragraph 或 after_table' };
    }
    if (insertAtDocumentStart && insertScope === 'after_table') {
      return { error: 'after_table 需要表格内的真实段落 ID，不能使用 insertParaID=0' };
    }
    const normalizedInsertParaID = insertAtDocumentStart ? 0 : normalizeParagraphParaID(insertParaID);
    if (normalizedInsertParaID === null) {
      return { error: 'generate_document 缺少有效 insertParaID；文档开头请传 0，其他位置请传真实 paraID' };
    }

    // 提取样式字典
    const styles = jsonData.styles || {};

    if (!doc) {
      return { error: '没有打开的目标文档' };
    }

    const tableCountBefore = (() => {
      try {
        return doc.Tables?.Count ?? doc.Content?.Tables?.Count ?? null;
      } catch (e) {
        return null;
      }
    })();

    // paragraphs 是唯一的有序内容流：普通项是段落，{tables:[...]} 项是表格块。
    // 严格按数组顺序展开，不再为表格猜测 paraIndex 或默认位置。
    const processedElements = expandOrderedDocumentBlocks(jsonData.paragraphs);
    const formulas = new Map();
    for (const { type, data } of processedElements) {
      const paragraphs = type === 'paragraph' ? [data] :
        (data.cells || []).flatMap(row => row.flatMap(cell => cell?.paragraphs || []));
      for (const paragraph of paragraphs) {
        for (const run of paragraph.runs || []) {
          const formula = prepareFormula(run);
          if (formula) {
            formulas.set(run, formula);
          } else if (!run.text && (run.url != null || run.type === 'inline' || run.type === 'floating')) {
            if (type === 'table') return { error: '新建表格时不能直接插图，请先建表再向目标单元格插图' };
            imagePaths.set(run, prepareImagePath(run));
          }
        }
      }
    }

    // 确定插入起始位置
    let targetCell = null;
    let targetCellStart = null;
    let splitAnchorMark = false;
    if (insertAtDocumentStart) {
      currentPos = doc.Content.Start;
      console.log('[generateDocxFromJSON] 将从文档起点插入');
    } else {
      // 通过段落ID定位插入位置（在指定段落之后插入）
      const totalParas = doc.Paragraphs.Count;
      let targetIndex = -1;
      for (let pi = 1; pi <= totalParas; pi++) {
        const para = doc.Paragraphs.Item(pi);
        const pid = getParagraphParaID(para);
        if (pid === normalizedInsertParaID) {
          targetIndex = pi;
          break;
        }
      }
      if (targetIndex < 0) {
        return { error: `insertParaID ${insertParaID} 未找到，请重新读取/搜索当前文档后再插入` };
      }
      const anchor = doc.Paragraphs.Item(targetIndex);
      const anchorRange = anchor.Range;
      currentPos = Number(anchorRange.End);
      const tableContext = resolveInsertionTableContext(doc, anchorRange);
      if (insertScope === 'after_table') {
        // Moving outside a table is now explicit, never an automatic
        // substitution for a paragraph anchor.
        const outerTable = tableContext.containingTables[0];
        if (!outerTable) return { error: 'after_table 需要表格内的段落 ID，尚未插入' };
        let following = null;
        for (let pi = 1; pi <= totalParas; pi++) {
          const range = doc.Paragraphs.Item(pi).Range;
          if (Number(range.Start) >= outerTable.end) {
            following = range;
            break;
          }
        }
        if (!following || resolveInsertionTableContext(doc, following).inTable) {
          return { error: '无法确认表格后存在安全的独立段落，尚未插入' };
        }
        currentPos = Number(following.Start);
      } else if (tableContext.inTable) {
        targetCell = tableContext.cell;
        if (!targetCell) return { error: '无法确认锚点所属的表格单元格，尚未插入' };
        targetCellStart = Number(targetCell.Range.Start);
        if (processedElements.some(element => element.type === 'table')) {
          return { error: '表格内生成仅支持段落、图片和公式；如需在表格外生成新表格，请使用 insertScope=after_table，尚未插入' };
        }
        if (processedElements.some(element => (element.data.runs || []).some(run =>
          typeof run.text === 'string' && /[\r\n\f\u0007]/.test(run.text)
        ))) {
          return { error: '表格内生成必须以独立 paragraphs 分段，run.text 不得包含段落或单元格结束符，尚未插入' };
        }
        const following = targetIndex < totalParas ? doc.Paragraphs.Item(targetIndex + 1) : null;
        if (!isParagraphInNativeCell(following, targetCell)) {
          // Last paragraph in this cell: split BEFORE the existing native
          // cell ending, and let the final generated paragraph own that mark.
          currentPos = paragraphContentEndBeforeMark(doc, anchorRange);
          splitAnchorMark = true;
        } else if (Number(following.Range.Start) !== currentPos) {
          return { error: '无法确认单元格内相邻段落的边界，尚未插入' };
        }
        assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
      } else if (tableContext.tables.some(item => item.start <= currentPos && currentPos < item.end)) {
        // A body paragraph ending at the next table's start must not insert
        // into that table. Split its own mark to stay before the table.
        if (processedElements.some(element => element.type === 'table')) {
          return { error: '锚点紧邻表格，无法安全插入新表格；请使用表格外的独立段落，尚未插入' };
        }
        currentPos = paragraphContentEndBeforeMark(doc, anchorRange);
        splitAnchorMark = true;
      }
    }
    if (!Number.isInteger(currentPos) || currentPos < 0) {
      return { error: `无法定位 insertParaID=${insertParaID} 的插入位置` };
    }

    if (formulas.size && !canInsertFormula(doc.Range(currentPos, currentPos))) {
      return { error: '此 WPS 客户端不支持插入原生公式' };
    }

    const insertStartPos = currentPos;  // 记录插入起始位置
    const originalEnd = doc.Content.End;
    // When inserting before an unused final paragraph mark, let the final
    // generated paragraph own that mark rather than leaving a blank behind.
    const reuseFinalMark = splitAnchorMark || (originalEnd - currentPos === 1 &&
      doc.Range(currentPos, originalEnd).Text === '\r');
    if (formulas.size || imagePaths.size) rollbackRange = { start: insertStartPos, endBefore: originalEnd };
    const insertedParagraphStyles = [];
    let docUsableWidth = getDocumentUsableWidth(doc);
    if (targetCell) {
      try {
        const cellWidth = Number(targetCell.Width);
        const padding = Number(targetCell.LeftPadding || 0) + Number(targetCell.RightPadding || 0);
        if (cellWidth > padding) docUsableWidth = Math.min(docUsableWidth, cellWidth - padding);
      } catch (e) {}
      cellInsertionStarted = processedElements.length > 0;
    }
    if (splitAnchorMark && processedElements.length) {
      assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
      doc.Range(currentPos, currentPos).Text = '\r';
      currentPos += 1;
      assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
    }

    for (let i = 0; i < processedElements.length; i++) {
      const element = processedElements[i];

      if (element.type === 'paragraph') {
        assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
        const para = element.data;
        const insertMark = i < processedElements.length - 1 || !reuseFinalMark;

        // 获取段落样式
        const pStyle = resolveStyle(styles, para.pStyle, DEFAULT_PSTYLE);
        const indentLeft = pStyle[PSTYLE.INDENT_LEFT] || 0;
        const indentRight = pStyle[PSTYLE.INDENT_RIGHT] || 0;

        // 处理空段落
        if (isEmptyParagraph(para)) {
          const paraStartPos = currentPos;
          if (insertMark) {
            assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
            const range = doc.Range(currentPos, currentPos);
            range.Text = '\r';
            currentPos += 1;
          }
          insertedParagraphStyles.push({ position: paraStartPos, pStyle: [...pStyle] });
          continue;
        }

        // 处理普通段落
        const paraStartPos = currentPos;

        if (para.runs && para.runs.length > 0) {
          for (const run of para.runs) {
            assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
            const formula = formulas.get(run);
            if (formula) {
              currentPos = insertFormula(doc, currentPos, formula);
              assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
              continue;
            }
            if (imagePaths.has(run)) {
              const imageMaxWidth = Math.max(targetCell ? 1 : 120, docUsableWidth - indentLeft - indentRight);
              insertImage(doc, run, imagePaths.get(run), currentPos, imageMaxWidth);
              currentPos += 1;
              assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
              continue;
            }

            // 文本 run
            const runText = run.text || '';
            if (!runText) {
              continue;
            }

            const rStyle = resolveStyle(styles, run.rStyle, DEFAULT_RSTYLE);
            const range = doc.Range(currentPos, currentPos);
            range.Text = runText;
            assertCellInsertionPosition(targetCell, currentPos + runText.length, targetCellStart);

            const insertedRange = doc.Range(currentPos, currentPos + runText.length);
            const font = insertedRange.Font;

            // 应用字符样式（直接使用JSON中的值）
            // 字体和字号
            if (rStyle[RSTYLE.FONT_NAME]) {
              font.Name = rStyle[RSTYLE.FONT_NAME];
            }
            if (rStyle[RSTYLE.FONT_SIZE]) {
              font.Size = rStyle[RSTYLE.FONT_SIZE];
            }

            // 字体样式 - 直接设置，不做条件判断
            font.Bold = rStyle[RSTYLE.BOLD] ? -1 : 0;
            font.Italic = rStyle[RSTYLE.ITALIC] ? -1 : 0;
            font.StrikeThrough = rStyle[RSTYLE.STRIKETHROUGH] ? -1 : 0;
            font.Superscript = rStyle[RSTYLE.SUPERSCRIPT] ? -1 : 0;
            font.Subscript = rStyle[RSTYLE.SUBSCRIPT] ? -1 : 0;

            // 下划线
            if (rStyle[RSTYLE.UNDERLINE]) {
              font.Underline = rStyle[RSTYLE.UNDERLINE];
              if (rStyle[RSTYLE.UNDERLINE_COLOR] && rStyle[RSTYLE.UNDERLINE_COLOR] !== '#000000') {
                font.UnderlineColor = parseRGBColor(rStyle[RSTYLE.UNDERLINE_COLOR]);
              }
            } else {
              font.Underline = 0;
            }

            // 颜色
            if (rStyle[RSTYLE.COLOR] && rStyle[RSTYLE.COLOR] !== '#000000') {
              font.Color = parseRGBColor(rStyle[RSTYLE.COLOR]);
            } else {
              font.Color = 0;
            }

            // 高亮（使用 Range 的 HighlightColorIndex）
            if (rStyle[RSTYLE.HIGHLIGHT]) {
              try {
                insertedRange.HighlightColorIndex = rStyle[RSTYLE.HIGHLIGHT];
              } catch (e) {
                // 如果 Range.HighlightColorIndex 不可用，尝试 Font
                try {
                  font.HighlightColorIndex = rStyle[RSTYLE.HIGHLIGHT];
                } catch (e2) {}
              }
            } else {
              try {
                insertedRange.HighlightColorIndex = 0;
              } catch (e) {
                try {
                  font.HighlightColorIndex = 0;
                } catch (e2) {}
              }
            }

            currentPos += runText.length;
          }
        }

        // 先记录样式，等段落分隔符全部插入后再应用。此时新文本仍与
        // 后面的原文属于同一段，提前设置 Style 会修改原有标题/段落。
        insertedParagraphStyles.push({ position: paraStartPos, pStyle: [...pStyle] });

        // 先建立段落边界，再设置段落格式。
        if (insertMark) {
          assertCellInsertionPosition(targetCell, currentPos, targetCellStart);
          const range = doc.Range(currentPos, currentPos);
          range.Text = '\r';
          currentPos += 1;
        }
      } else if (element.type === 'table') {
        currentPos = generateTable(doc, element.data, currentPos, styles, formulas);
        if (i < processedElements.length - 1) {
          // Some WPS versions resolve a collapsed range at the table end
          // to its final cell. Use the next body paragraph on those hosts.
          const probe = doc.Range(currentPos, currentPos);
          let inTable = false;
          try {
            inTable = [true, 1, -1].includes(probe.Information?.(12)); // wdWithInTable
          } catch (e) {}
          if (inTable) {
            let nextParagraph = null;
            for (let index = 1; index <= doc.Paragraphs.Count; index++) {
              const range = doc.Paragraphs.Item(index).Range;
              if (range.Start >= currentPos) {
                if (!range.Tables?.Count) nextParagraph = range.Start;
                break;
              }
            }
            if (nextParagraph === null) throw new Error('无法定位表格后的段落');
            currentPos = nextParagraph;
          }
        }
      }
    }

    // 段落结束符均已落定后应用 pStyle。尤其是向已有修订内容后继续
    // 写入时，WPS 否则可能用锚点空段落的格式覆盖英文摘要等后续内容。
    for (const item of insertedParagraphStyles) {
      assertCellInsertionPosition(targetCell, item.position, targetCellStart);
      if (targetCell) {
        const paragraph = doc.Range(item.position, item.position).Paragraphs.Item(1);
        if (!isParagraphInNativeCell(paragraph, targetCell) ||
            Number(paragraph.Range.Start) !== item.position) {
          throw new Error('新段落的边界无法核对，已停止设置格式');
        }
      }
      const styled = applyParagraphStyleAtPosition(doc, item.position, item.pStyle);
      if (targetCell && !styled) throw new Error('未能设置单元格内的新段落格式');
    }
    assertCellInsertionPosition(targetCell, currentPos, targetCellStart);

    const lastParagraph = getParagraphLocationAtPosition(
      doc,
      processedElements.at(-1)?.type === 'paragraph'
        ? insertedParagraphStyles.at(-1).position
        : Math.max(insertStartPos, currentPos - 1)
    );
    if (targetCell && processedElements.length && (!lastParagraph ||
        !isParagraphInNativeCell(doc.Paragraphs.Item(lastParagraph.paraIndex + 1), targetCell))) {
      throw new Error('未能确认最后一个生成段落仍位于目标单元格，请重新读取文档');
    }

    revealInsertedRange(doc, insertStartPos, currentPos);

    try {
      const tableCountAfter = doc.Tables?.Count ?? doc.Content?.Tables?.Count ?? null;
      console.log(
        '[generateDocxFromJSON] 插入完成:',
        `range=${insertStartPos}-${currentPos}`,
        `elements=${processedElements.length}`,
        `tables=${tableCountBefore ?? '?'}->${tableCountAfter ?? '?'}`
      );
    } catch (e) {
      void e;
    }

    return {
      success: true,
      message: '文档生成成功！',
      doc,
      startPos: insertStartPos,
      endPos: currentPos,
      lastParagraph,
      nextInsertScope: processedElements.at(-1)?.type === 'table' ? 'after_table' : 'after_paragraph'
    };
  } catch (error) {
    if (rollbackRange) {
      const { start, endBefore } = rollbackRange;
      try {
        const insertedLength = doc.Content.End - endBefore;
        // A failed native picture call can leave the document in an unknown state.
        // Never infer a deletion range from an unrelated change in document length.
        if (imagePaths.size && start + insertedLength !== currentPos) {
          throw new Error('无法确认图片插入范围');
        }
        if (insertedLength > 0) doc.Range(start, start + insertedLength).Delete();
        if (doc.Content.End !== endBefore) throw new Error('插入范围未能完全回退');
      } catch (rollbackError) {
        return { error: `生成文档失败: ${error.message}。请重新读取目标区域，检查是否已写入部分内容。` };
      }
    }
    return { error: '生成文档失败: ' + error.message + (cellInsertionStarted
      ? '。可能已写入部分内容，请重新读取目标单元格后再操作。' : '') };
  }
}

// ============== 段落编辑 ==============

/**
 * Replace the text content of one paragraph, leaving its paragraph mark and
 * paragraph formatting untouched. The caller can wrap this operation in
 * beginTrackedEdit/finishTrackedEdit so WPS records a native replacement.
 *
 * @param {number|string} paraID
 * @param {Array<Object>} runs - text or LaTeX formula runs
 * @param {Object} [docOverride]
 * @returns {{success:boolean, paraID?:number, startPos?:number, endPos?:number, replacedTextLength?:number, error?:string}}
 */
function editDocxParagraph(paraID, runs, docOverride) {
  const normalizedParaID = Number(paraID);
  if (!Number.isInteger(normalizedParaID)) {
    return { success: false, error: 'paraID 必须是整数' };
  }
  if (!Array.isArray(runs)) {
    return { success: false, error: 'runs 必须是数组' };
  }

  const doc = docOverride || (typeof window !== 'undefined' ? window.Application?.ActiveDocument : null);
  if (!doc) {
    return { success: false, error: '没有打开的文档' };
  }

  let paragraph = null;
  let paragraphIndex = null;
  const totalParas = Number(doc.Paragraphs?.Count || 0);
  for (let index = 1; index <= totalParas; index++) {
    try {
      const candidate = doc.Paragraphs.Item(index);
      if (Number(getParagraphParaID(candidate)) === normalizedParaID) {
        paragraph = candidate;
        paragraphIndex = index - 1;
        break;
      }
    } catch (error) {
      void error;
    }
  }
  if (!paragraph) {
    return { success: false, paraID: normalizedParaID, error: `未找到 paraID=${normalizedParaID} 的段落` };
  }

  const replacementRuns = [];
  for (const run of runs) {
    if (!run || typeof run !== 'object') {
      continue;
    }
    try {
      const formula = prepareFormula(run);
      if (formula) {
        replacementRuns.push({ formula });
        continue;
      }
    } catch (error) {
      return { success: false, paraID: normalizedParaID, error: error.message };
    }
    if (run.url && run.text === undefined) {
      return { success: false, paraID: normalizedParaID, error: 'edit_document 暂不支持图片 run' };
    }
    if (run.text !== undefined && run.text !== null && String(run.text).length > 0) {
      const text = String(run.text);
      if (/[\r\n]/.test(text)) {
        return { success: false, paraID: normalizedParaID, error: 'runs.text 不能包含换行符' };
      }
      if (run.rStyle != null && (!Array.isArray(run.rStyle) || run.rStyle.length !== 11)) {
        return { success: false, paraID: normalizedParaID, error: '字符样式未解析，尚未修改文档；请重新读取文档后再编辑' };
      }
      replacementRuns.push({ text, rStyle: run.rStyle });
    }
  }

  try {
    const paraRange = paragraph.Range;
    const startPos = Number(paraRange.Start);
    const rawEndPos = Number(paraRange.End);
    if (!Number.isFinite(startPos) || !Number.isFinite(rawEndPos)) {
      return { success: false, paraID: normalizedParaID, error: '目标段落没有有效的 Range' };
    }

    // Range.Text may expose a cell's ending as \r\u0007, while native Range
    // positions can count the cell ending differently. Inspect the shortened
    // range instead of deriving its length from the JavaScript text length.
    let contentEnd = Math.max(startPos, rawEndPos - 1);
    let contentRange = doc.Range(startPos, contentEnd);
    let contentText = String(contentRange.Text || '');
    while (contentEnd > startPos && (contentText.endsWith('\r') || contentText.endsWith('\u0007'))) {
      contentEnd -= 1;
      contentRange = doc.Range(startPos, contentEnd);
      contentText = String(contentRange.Text || '');
    }
    const replacedTextLength = Math.max(0, contentEnd - startPos);
    const originalText = String(paraRange.Text || '').replace(/[\r\n\u0007]+$/, '');
    const hasFormulas = replacementRuns.some(run => run.formula);
    if (hasFormulas && !canInsertFormula(doc.Range(startPos, startPos))) {
      throw new Error('此 WPS 客户端不支持插入原生公式');
    }
    if (!hasFormulas && contentEnd > startPos) contentRange.Delete();

    const endBefore = hasFormulas ? doc.Content.End : null;
    let currentPos = startPos;
    try {
      for (const run of replacementRuns) {
        if (run.formula) {
          currentPos = insertFormula(doc, currentPos, run.formula);
          continue;
        }
        const range = doc.Range(currentPos, currentPos);
        range.Text = run.text;
        const insertedRange = doc.Range(currentPos, currentPos + run.text.length);
        // A read_document rStyle is a reference ID and edit_document has no
        // separate style dictionary. Apply only inline style arrays when callers
        // provide them; otherwise WPS inherits the existing paragraph character
        // formatting instead of resetting it to a default style.
        if (Array.isArray(run.rStyle)) {
          const rStyle = resolveStyle({}, run.rStyle, DEFAULT_RSTYLE);
          const font = insertedRange.Font;
          if (rStyle[RSTYLE.FONT_NAME]) {
            font.Name = rStyle[RSTYLE.FONT_NAME];
          }
          if (rStyle[RSTYLE.FONT_SIZE]) {
            font.Size = rStyle[RSTYLE.FONT_SIZE];
          }
          font.Bold = rStyle[RSTYLE.BOLD] ? -1 : 0;
          font.Italic = rStyle[RSTYLE.ITALIC] ? -1 : 0;
          font.StrikeThrough = rStyle[RSTYLE.STRIKETHROUGH] ? -1 : 0;
          font.Superscript = rStyle[RSTYLE.SUPERSCRIPT] ? -1 : 0;
          font.Subscript = rStyle[RSTYLE.SUBSCRIPT] ? -1 : 0;
          font.Underline = rStyle[RSTYLE.UNDERLINE] || 0;
          if (rStyle[RSTYLE.UNDERLINE_COLOR]) {
            font.UnderlineColor = parseRGBColor(rStyle[RSTYLE.UNDERLINE_COLOR]);
          }
          if (rStyle[RSTYLE.COLOR]) {
            font.Color = parseRGBColor(rStyle[RSTYLE.COLOR]);
          }
          if (rStyle[RSTYLE.HIGHLIGHT] != null) {
            try {
              insertedRange.HighlightColorIndex = rStyle[RSTYLE.HIGHLIGHT];
            } catch (error) {
              void error;
            }
          }
        }
        currentPos += run.text.length;
      }
    } catch (error) {
      // Stage the replacement before deleting the original when native insertion can fail.
      const insertedLength = hasFormulas ? doc.Content.End - endBefore : 0;
      if (insertedLength > 0) doc.Range(startPos, startPos + insertedLength).Delete();
      throw error;
    }
    if (hasFormulas && replacedTextLength > 0) {
      doc.Range(currentPos, currentPos + replacedTextLength).Delete();
    }

    // No paragraph marks were inserted/deleted, so the index is unchanged.
    // Avoid selecting the cell and scanning/page-probing all earlier paragraphs
    // after every edit in a large table.
    let location = null;
    try {
      const editedParagraph = doc.Paragraphs.Item(paragraphIndex + 1);
      location = getParagraphLocation(doc, editedParagraph, paragraphIndex);
    } catch (error) {
      console.warn('[editDocxParagraph] 段落已更新，但无法读取位置元信息:', error);
    }
    return {
      success: true,
      paraID: normalizedParaID,
      startPos,
      endPos: currentPos,
      replacedTextLength,
      originalText,
      paragraph: location
    };
  } catch (error) {
    return { success: false, paraID: normalizedParaID, error: error?.message || String(error) };
  }
}

// ============== 段落删除 ==============

/**
 * Delete one inclusive, document-ordered paraID range, including whole tables.
 * Validate both endpoints and table boundaries before making any mutation.
 */
function deleteDocxPara(startParaID, endParaID = null, docOverride) {
  const startID = normalizeParagraphParaID(startParaID);
  const endID = endParaID === null || endParaID === undefined ? startID : normalizeParagraphParaID(endParaID);
  const result = {
    success: false, deletedCount: 0, deletedTableCount: 0,
    deletedParaIDs: [], failedParaIDs: [], missingParaIDs: []
  };
  if (startID === null || endID === null) {
    return { ...result, message: '必须提供有效的 startParaID / endParaID；不接受 paraIDs 列表或索引' };
  }
  const doc = docOverride || window.Application?.ActiveDocument;
  if (!doc) {
    return { ...result, message: '没有打开的文档' };
  }

  try {
    const paragraphs = [];
    for (let i = 1; i <= doc.Paragraphs.Count; i++) {
      const para = doc.Paragraphs.Item(i);
      paragraphs.push({ paraID: getParagraphParaID(para), start: para.Range.Start, end: para.Range.End });
    }
    const first = paragraphs.findIndex(para => para.paraID === startID);
    const last = paragraphs.findIndex(para => para.paraID === endID);
    result.missingParaIDs = [...new Set([startID, endID])].filter(id => !paragraphs.some(p => p.paraID === id));
    if (result.missingParaIDs.length) {
      return { ...result, message: '起止 paraID 未找到；请重新读取文档' };
    }
    if (last < first) {
      return { ...result, message: 'endParaID 在文档中早于 startParaID' };
    }

    const targets = paragraphs.slice(first, last + 1);
    const start = targets[0].start;
    const end = targets[targets.length - 1].end;
    result.requestedCount = targets.length;
    result.targetRange = { start, end };
    result.replacementInsertParaID = first > 0 ? paragraphs[first - 1].paraID : 0;
    if (result.replacementInsertParaID === null) {
      return { ...result, message: '无法确定删除范围之前的插入锚点；请重新读取文档' };
    }

    const tables = [];
    const collection = doc.Content?.Tables || doc.Tables;
    for (let i = 1; i <= (collection?.Count || 0); i++) {
      const table = collection.Item(i);
      const range = table.Range;
      if (range.Start >= end || range.End <= start) {
        continue;
      }
      if (range.Start < start || range.End > end) {
        return { ...result, message: '删除范围只覆盖了部分表格；请使用完整表格的 paraID / endParaID，或表格外的起止段落' };
      }
      tables.push({ table, start: range.Start, end: range.End });
    }
    // Deleting an outer table also removes its nested tables. Do not execute
    // a second deletion against a child table whose native object has vanished.
    const outerTables = tables.filter(item => !tables.some(other =>
      other !== item && other.start <= item.start && other.end >= item.end
      && (other.start < item.start || other.end > item.end)
    )).sort((a, b) => a.start - b.start);
    const operations = [];
    let cursor = start;
    for (const table of outerTables) {
      if (cursor < table.start) {
        operations.push({ start: cursor, end: table.start });
      }
      operations.push({ ...table, tableCount: tables.filter(t => t.start >= table.start && t.end <= table.end).length });
      cursor = table.end;
    }
    if (cursor < end) {
      operations.push({ start: cursor, end });
    }

    // Delete native tables explicitly (Range.Delete can leave their structure).
    // Execute from the end so earlier character offsets stay valid.
    for (const operation of operations.reverse()) {
      try {
        if (operation.table) {
          operation.table.Delete();
        } else {
          doc.Range(operation.start, operation.end).Delete();
        }
        const removed = targets.filter(p => p.start >= operation.start && p.start < operation.end);
        result.deletedCount += removed.length;
        result.deletedParaIDs.push(...removed.map(p => p.paraID).filter(id => id !== null));
        result.deletedTableCount += operation.tableCount || 0;
      } catch (error) {
        result.failedParaIDs = targets.map(p => p.paraID).filter(id => id !== null && !result.deletedParaIDs.includes(id));
        return { ...result, requiresRead: true, message: `范围删除未完成：${error.message}` };
      }
    }
    return { ...result, success: true, message: `已删除范围内 ${result.deletedCount} 个段落、${result.deletedTableCount} 个表格` };
  } catch (error) {
    return { ...result, requiresRead: true, message: `无法删除范围：${error.message}` };
  }
}

// WPS/Word WdBreakType values. Keep the public API descriptive and map to
// native constants only at the document boundary.
const INSERT_BREAK_TYPES = Object.freeze({
  wdLineBreak: 6,
  wdPageBreak: 7,
  wdSectionBreakNextPage: 2
});

/**
 * Insert a native break immediately after the paragraph identified by paraID.
 * The insertion point is before the paragraph mark so the break belongs to
 * the target paragraph's trailing position.
 *
 * @param {number|string} paraID
 * @param {'wdLineBreak'|'wdPageBreak'|'wdSectionBreakNextPage'} breakType
 * @param {Object} [docOverride]
 * @returns {{success: boolean, paraID?: number, breakType?: string, position?: number, error?: string}}
 */
function insertBreakAfterParagraph(paraID, breakType, docOverride) {
  const normalizedParaID = Number(paraID);
  if (!Number.isInteger(normalizedParaID)) {
    return { success: false, error: 'paraID 必须是整数' };
  }
  if (!Object.prototype.hasOwnProperty.call(INSERT_BREAK_TYPES, breakType)) {
    return { success: false, error: 'breakType 必须是 wdLineBreak、wdPageBreak 或 wdSectionBreakNextPage' };
  }

  const doc = docOverride || (typeof window !== 'undefined' ? window.Application?.ActiveDocument : null);
  if (!doc) {
    return { success: false, error: '没有打开的文档' };
  }

  const totalParas = Number(doc.Paragraphs?.Count || 0);
  for (let i = 1; i <= totalParas; i++) {
    let para;
    try {
      para = doc.Paragraphs.Item(i);
      const rawParaID = getParagraphParaID(para);
      if (rawParaID === null || rawParaID === undefined || rawParaID === '' || Number(rawParaID) !== normalizedParaID) {
        continue;
      }

      const start = Number(para.Range.Start);
      const end = Number(para.Range.End);
      if (!Number.isFinite(start) || !Number.isFinite(end)) {
        return { success: false, error: `段落 ${normalizedParaID} 没有有效的 Range` };
      }
      const position = Math.max(start, end - 1);
      const beforePages = getParagraphPageRange(doc, para.Range);
      const range = doc.Range(position, position);
      range.InsertBreak(INSERT_BREAK_TYPES[breakType]);
      try {
        doc.Repaginate?.();
      } catch (error) {
        void error;
      }
      const paragraphAfterBreak = findParagraphAfterBreak(
        doc,
        position,
        beforePages.pageEnd ?? null,
        breakType
      );
      return {
        success: true,
        paraID: normalizedParaID,
        breakType,
        position,
        paragraphAfterBreak
      };
    } catch (error) {
      return { success: false, error: error?.message || String(error) };
    }
  }

  return { success: false, error: `未找到 paraID=${normalizedParaID} 的段落` };
}

// ============== 导出 ==============

export default {
  // 主要函数
  parseDocxToJSON,
  readLightweightParagraphRuns,
  generateDocxFromJSON,
  editDocxParagraph,
  deleteDocxPara,
  insertBreakAfterParagraph,

  // 辅助函数（供外部使用）
  cleanText,
  cleanCellText,
  getCellParagraphRuns,
  parseCellParagraphs,
  parseTable,
  generateTable,
  makeInlineImageRun,
  exportImageToTemp,
  deduplicateStyles,
  resolveStyle,
  getParagraphParaID,
  getParagraphPageRange,
  getParagraphLocationAtPosition,
  isDocumentStartInsertParaID,
  expandOrderedDocumentBlocks,
  orderReadDocumentBlocks,
  isCharacterInsideInlineImage,

  // 样式数组常量
  PSTYLE,
  RSTYLE,
  CSTYLE,

  // 样式数组创建函数
  makePStyle,
  makeRStyle,
  makeCStyle,

  // 格式转换函数
  getAlignmentName,
  getAlignmentValue,
  applyParagraphStyleAtPosition,
  getTableAlignmentName,
  getTableAlignmentValue,
  getCellVerticalAlignmentName,
  getCellVerticalAlignmentValue,
  getWrapTypeName,
  getWrapTypeValue,
  getTabAlignmentName,
  getTabAlignmentValue,
  getTabLeaderName,
  getTabLeaderValue,
  getRGBColor,
  parseRGBColor
};

// 也支持命名导出
export {
  parseDocxToJSON,
  readLightweightParagraphRuns,
  generateDocxFromJSON,
  editDocxParagraph,
  deleteDocxPara,
  insertBreakAfterParagraph,
  cleanText,
  cleanCellText,
  getCellParagraphRuns,
  parseCellParagraphs,
  parseTable,
  generateTable,
  makeInlineImageRun,
  exportImageToTemp,
  deduplicateStyles,
  resolveStyle,
  getParagraphParaID,
  getParagraphPageRange,
  getParagraphLocationAtPosition,
  isDocumentStartInsertParaID,
  expandOrderedDocumentBlocks,
  orderReadDocumentBlocks,
  isCharacterInsideInlineImage,
  PSTYLE,
  RSTYLE,
  CSTYLE,
  makePStyle,
  makeRStyle,
  makeCStyle,
  getAlignmentName,
  getAlignmentValue,
  applyParagraphStyleAtPosition,
  getTableAlignmentName,
  getTableAlignmentValue,
  getCellVerticalAlignmentName,
  getCellVerticalAlignmentValue,
  getWrapTypeName,
  getWrapTypeValue,
  getTabAlignmentName,
  getTabAlignmentValue,
  getTabLeaderName,
  getTabLeaderValue,
  getRGBColor,
  parseRGBColor
};
