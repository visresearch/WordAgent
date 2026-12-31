// Both add-ins query the same document JSON structure using their own paragraph IDs and run text.
export function createDocxQuery({ PSTYLE, RSTYLE, getRunText, normalizeParaId }) {
  // Full reads de-duplicate styles into docJson.styles. Resolve references only
  // for matching, leaving the original IDs in cached reads and returned matches.
  function styleValues(ref, styles) {
    const values = typeof ref === "string" ? styles?.[ref] : ref;
    return Array.isArray(values) ? values : [];
  }

  function resolveParagraph(para, styles) {
    return {
      ...para,
      pStyle: styleValues(para.pStyle, styles),
      runs: para.runs?.map(run => ({ ...run, rStyle: styleValues(run.rStyle, styles) })),
    };
  }

  function collectSearchableParagraphs(docJson) {
    const collected = [];
    let sourceOrder = 0;
    let hasOrderedTableBlocks = false;

    const addParagraph = (paragraph) => {
      if (paragraph && typeof paragraph === "object") {
        collected.push({ paragraph, sourceOrder: sourceOrder++ });
      }
    };

    const addTable = (table) => {
      for (const row of table?.cells || []) {
        for (const cell of row || []) {
          if (Array.isArray(cell?.paragraphs) && cell.paragraphs.length > 0) {
            cell.paragraphs.forEach(addParagraph);
          }
          for (const nestedTable of cell?.tables || []) {
            addTable(nestedTable);
          }
        }
      }
    };

    for (const block of docJson?.paragraphs || []) {
      if (Array.isArray(block?.tables)) {
        hasOrderedTableBlocks = true;
        block.tables.forEach(addTable);
      } else {
        addParagraph(block);
      }
    }

    if (!hasOrderedTableBlocks) {
      (docJson?.tables || []).forEach(addTable);
    }

    if (collected.every(({ paragraph }) => Number.isInteger(paragraph?.paraIndex))) {
      collected.sort(
        (left, right) =>
          left.paragraph.paraIndex - right.paragraph.paraIndex || left.sourceOrder - right.sourceOrder
      );
    }

    return collected.map(({ paragraph }) => paragraph);
  }

  function isPlainTextSearch(filters) {
    const keys = Object.keys(filters || {});
    return (
      keys.length > 0 &&
      keys.every((key) => ["text", "regex", "regexFlags"].includes(key)) &&
      Boolean(filters.text || filters.regex)
    );
  }

  // ============== Query 执行器 ==============

  /**
   * 执行 Query DSL 查询
   * @param {Object} docJson - 完整文档 JSON
   * @param {Object} queryDSL - Query DSL 对象
   * @returns {Object} 查询结果
   */
  function executeQuery(docJson, queryDSL) {
    const paragraphs = collectSearchableParagraphs(docJson);
    const { query, context = 1, highlight = true, size = 50 } = queryDSL;

    if (!paragraphs.length) {
      return { found: false, matchedIndices: [], paragraphs: [], total: 0 };
    }

    // 执行查询，获取匹配的索引
    const matchedIndices = executeQueryClause(
      paragraphs.map(para => resolveParagraph(para, docJson.styles)), query
    );

    // 限制数量
    const limitedIndices = matchedIndices.slice(0, size);

    // 扩展上下文
    const expandedIndices = expandContext(limitedIndices, paragraphs.length, context);

    // 提取匹配的段落（带元信息）
    const matchedParagraphs = extractParagraphs(
      paragraphs,
      expandedIndices,
      limitedIndices,
      query,
      highlight
    );

    return {
      found: matchedParagraphs.length > 0,
      matchedIndices: limitedIndices,
      matchedCount: limitedIndices.length,
      totalParagraphs: paragraphs.length,
      paragraphs: matchedParagraphs,
      query: queryDSL, // 返回原查询，便于调试
    };
  }

  /**
   * 执行查询子句
   * @param {Array} paragraphs - 段落数组
   * @param {Object} clause - 查询子句
   * @returns {Array} 匹配的索引数组
   */
  function executeQueryClause(paragraphs, clause) {
    if (!clause) {
      return [];
    }

    // Bool 查询
    if (clause.must || clause.should || clause.must_not) {
      return executeBoolQuery(paragraphs, clause);
    }

    // Match 查询
    if (clause.match) {
      return executeMatchQuery(paragraphs, clause.match);
    }

    // Range 查询
    if (clause.range) {
      return executeRangeQuery(paragraphs, clause.range);
    }

    // Term 查询
    if (clause.term) {
      return executeTermQuery(paragraphs, clause.term);
    }

    // Match All
    if (clause.match_all !== undefined) {
      return paragraphs.map((_, i) => i);
    }

    return [];
  }

  /**
   * 执行 Bool 查询
   */
  function executeBoolQuery(paragraphs, bool) {
    const { must = [], should = [], must_not = [], minimum_should_match = 1 } = bool;

    // 初始化：所有段落都是候选
    let candidates = new Set(paragraphs.map((_, i) => i));

    // 处理 must - 交集
    for (const clause of must) {
      const matches = new Set(executeQueryClause(paragraphs, clause));
      candidates = new Set([...candidates].filter((i) => matches.has(i)));
    }

    // 处理 must_not - 排除
    for (const clause of must_not) {
      const matches = new Set(executeQueryClause(paragraphs, clause));
      candidates = new Set([...candidates].filter((i) => !matches.has(i)));
    }

    // 处理 should - 至少匹配 N 个
    if (should.length > 0) {
      const shouldMatches = should.map((clause) => new Set(executeQueryClause(paragraphs, clause)));

      candidates = new Set(
        [...candidates].filter((i) => {
          const matchCount = shouldMatches.filter((set) => set.has(i)).length;
          return matchCount >= minimum_should_match;
        })
      );
    }

    return [...candidates].sort((a, b) => a - b);
  }

  /**
   * 执行 Match 查询
   */
  function executeMatchQuery(paragraphs, match) {
    const { field = "text", query, fuzzy = false } = match;
    const matches = [];

    paragraphs.forEach((para, index) => {
      const fieldValue = getFieldValue(para, field);
      if (fieldValue === null) {
        return;
      }

      const haystack = String(fieldValue).toLowerCase();
      const needle = String(query).toLowerCase();

      if (fuzzy) {
        // 模糊匹配：检查是否包含部分关键词
        const keywords = needle.split(/\s+/);
        if (keywords.some((kw) => haystack.includes(kw))) {
          matches.push(index);
        }
      } else {
        // 精确包含
        if (haystack.includes(needle)) {
          matches.push(index);
        }
      }
    });

    return matches;
  }

  /**
   * 执行 Range 查询
   */
  function executeRangeQuery(paragraphs, range) {
    const { field = "index", gte, lte, gt, lt } = range;
    const matches = [];
    const total = paragraphs.length;

    paragraphs.forEach((para, index) => {
      let value;

      if (field === "index") {
        value = index;
      } else if (field === "paraIndex") {
        value = para.paraIndex ?? 0;
      } else {
        return;
      }

      // 处理负数索引（倒数）
      const normalizeIndex = (val) => {
        if (val === undefined || val === null) {
          return null;
        }
        return val < 0 ? total + val : val;
      };

      const normalizedGte = normalizeIndex(gte);
      const normalizedLte = normalizeIndex(lte);
      const normalizedGt = normalizeIndex(gt);
      const normalizedLt = normalizeIndex(lt);

      let pass = true;
      if (normalizedGte !== null && value < normalizedGte) {
        pass = false;
      }
      if (normalizedLte !== null && value > normalizedLte) {
        pass = false;
      }
      if (normalizedGt !== null && value <= normalizedGt) {
        pass = false;
      }
      if (normalizedLt !== null && value >= normalizedLt) {
        pass = false;
      }

      if (pass) {
        matches.push(index);
      }
    });

    return matches;
  }

  /**
   * 执行 Term 查询
   */
  function executeTermQuery(paragraphs, term) {
    const { field, value } = term;
    const matches = [];

    paragraphs.forEach((para, index) => {
      let fieldValue;

      switch (field) {
        case "isEmpty":
          fieldValue = !para.text && (!para.runs || para.runs.length === 0);
          break;
        case "isHeading": {
          const styleName = para.pStyle?.[PSTYLE.STYLE_NAME] || "";
          fieldValue = styleName.includes("标题") || styleName.toLowerCase().includes("heading");
          break;
        }
        case "isBold":
          fieldValue = para.runs?.some((run) => run.rStyle?.[RSTYLE.BOLD]) || false;
          break;
        case "hasHighlight":
          fieldValue = para.runs?.some((run) => run.rStyle?.[RSTYLE.HIGHLIGHT] > 0) || false;
          break;
        default:
          return;
      }

      if (fieldValue === value) {
        matches.push(index);
      }
    });

    return matches;
  }

  /**
   * 获取段落字段值
   */
  function getFieldValue(para, field) {
    switch (field) {
      case "text":
        return para.text || para.runs?.map(getRunText).join("") || "";
      case "styleName":
        return para.pStyle?.[PSTYLE.STYLE_NAME] || "";
      case "fontName":
        return para.runs?.[0]?.rStyle?.[RSTYLE.FONT_NAME] || "";
      default:
        return null;
    }
  }

  /**
   * 扩展上下文
   */
  function expandContext(indices, total, context) {
    const expanded = new Set();

    for (const idx of indices) {
      for (let i = Math.max(0, idx - context); i <= Math.min(total - 1, idx + context); i++) {
        expanded.add(i);
      }
    }

    return [...expanded].sort((a, b) => a - b);
  }

  /**
   * 提取段落并标记
   */
  function extractParagraphs(paragraphs, expandedIndices, matchedIndices, query, highlight) {
    const matchedSet = new Set(matchedIndices);

    return expandedIndices.map((idx) => {
      const para = paragraphs[idx];
      const isTarget = matchedSet.has(idx);

      // 获取匹配关键词（用于高亮）
      let highlightKeywords = [];
      if (highlight && isTarget && query?.match?.query) {
        highlightKeywords = [query.match.query];
      }

      return {
        index: idx,
        isTarget, // 是否是目标段落（vs 上下文段落）
        highlightKeywords,
        ...para,
      };
    });
  }

  // ============== 文档摘要生成 ==============

  /**
   * 生成文档摘要（用于发送给定位 Agent）
   * 摘要很小，可以安全地发送给 LLM
   *
   * @param {Object} docJson - 完整文档 JSON
   * @returns {Object} 文档摘要
   */
  function generateSummary(docJson) {
    const blocks = docJson.paragraphs || [];
    const paragraphs = blocks.filter((block) => !Array.isArray(block?.tables))
      .map(para => resolveParagraph(para, docJson.styles));
    const tables = [
      ...(docJson.tables || []),
      ...blocks.flatMap((block) => (Array.isArray(block?.tables) ? block.tables : [])),
    ];

    // 提取所有标题
    const headings = [];
    paragraphs.forEach((para, index) => {
      const styleName = para.pStyle?.[PSTYLE.STYLE_NAME] || "";
      const text = getFieldValue(para, "text").substring(0, 80);

      if (styleName.includes("标题") || styleName.toLowerCase().includes("heading")) {
        headings.push({
          index,
          level: styleName.match(/\d/) ? parseInt(styleName.match(/\d/)[0]) : 1,
          text: text.trim(),
        });
      }
    });

    // 提取首尾段落预览
    const firstPara = getFieldValue(paragraphs[0] || {}, "text").substring(0, 100);
    const lastPara = getFieldValue(paragraphs[paragraphs.length - 1] || {}, "text").substring(0, 100);

    // 统计格式特征
    let highlightCount = 0;
    let boldCount = 0;
    paragraphs.forEach((para) => {
      if (para.runs?.some((r) => r.rStyle?.[RSTYLE.HIGHLIGHT] > 0)) {
        highlightCount++;
      }
      if (para.runs?.some((r) => r.rStyle?.[RSTYLE.BOLD])) {
        boldCount++;
      }
    });

    return {
      paragraphCount: paragraphs.length,
      tableCount: tables.length,
      headings,
      firstParagraph: firstPara,
      lastParagraph: lastPara,
      stats: {
        highlightCount,
        boldCount,
        headingCount: headings.length,
      },
    };
  }

  // ============== Style Query 执行器 ==============

  /**
   * 数值范围匹配
   * @param {number} value - 实际值
   * @param {number|Object} filter - 精确值 或 {gt, lt, gte, lte} 范围对象
   * @returns {boolean}
   */
  function matchNumber(value, filter) {
    if (typeof filter === "number") {
      return value === filter;
    }
    if (typeof filter === "object" && filter !== null) {
      if (filter.gt !== undefined && value <= filter.gt) {
        return false;
      }
      if (filter.lt !== undefined && value >= filter.lt) {
        return false;
      }
      if (filter.gte !== undefined && value < filter.gte) {
        return false;
      }
      if (filter.lte !== undefined && value > filter.lte) {
        return false;
      }
      return true;
    }
    return false;
  }

  /**
   * 构造安全的正则对象（非法正则返回 null）
   * @param {string} pattern
   * @param {string} flags
   * @returns {RegExp|null}
   */
  function buildRegex(pattern, flags = "i") {
    if (!pattern || typeof pattern !== "string") {
      return null;
    }
    try {
      return new RegExp(pattern, typeof flags === "string" ? flags : "i");
    } catch (err) {
      console.warn("[docxQuery] 非法正则表达式，已忽略:", pattern, flags, err?.message || err);
      return null;
    }
  }

  /**
   * 检查 run 是否匹配 filters
   * @param {Object} run - run 对象 {text, rStyle}
   * @param {Object} filters - 筛选条件
   * @returns {boolean}
   */
  function matchRunFilters(run, filters, styles) {
    const rs = styleValues(run.rStyle, styles);
    if (!rs.length) return false;
    const textRegex = buildRegex(filters.regex, filters.regexFlags);

    for (const [key, expected] of Object.entries(filters)) {
      switch (key) {
        case "text":
          if (!getRunText(run).toLowerCase().includes(String(expected).toLowerCase())) {
            return false;
          }
          break;
        case "regex":
          if (!textRegex) {
            return false;
          }
          textRegex.lastIndex = 0;
          if (!textRegex.test(getRunText(run))) {
            return false;
          }
          break;
        case "fontName":
          if ((rs[RSTYLE.FONT_NAME] || "").toLowerCase() !== String(expected).toLowerCase()) {
            return false;
          }
          break;
        case "fontSize":
          if (rs[RSTYLE.FONT_SIZE] == null || !matchNumber(rs[RSTYLE.FONT_SIZE], expected)) {
            return false;
          }
          break;
        case "bold":
          if (rs[RSTYLE.BOLD] == null || !!rs[RSTYLE.BOLD] !== !!expected) {
            return false;
          }
          break;
        case "italic":
          if (rs[RSTYLE.ITALIC] == null || !!rs[RSTYLE.ITALIC] !== !!expected) {
            return false;
          }
          break;
        case "underline":
          if (rs[RSTYLE.UNDERLINE] == null) return false;
          if (typeof expected === "boolean") {
            if (expected && !rs[RSTYLE.UNDERLINE]) {
              return false;
            }
            if (!expected && rs[RSTYLE.UNDERLINE]) {
              return false;
            }
          } else {
            if (rs[RSTYLE.UNDERLINE] !== expected) {
              return false;
            }
          }
          break;
        case "color":
          if ((rs[RSTYLE.COLOR] || "").toUpperCase() !== String(expected).toUpperCase()) {
            return false;
          }
          break;
        case "highlight":
          if (rs[RSTYLE.HIGHLIGHT] == null) return false;
          if (typeof expected === "boolean") {
            if (expected && !rs[RSTYLE.HIGHLIGHT]) {
              return false;
            }
            if (!expected && rs[RSTYLE.HIGHLIGHT]) {
              return false;
            }
          } else {
            if (rs[RSTYLE.HIGHLIGHT] !== expected) {
              return false;
            }
          }
          break;
        case "strikethrough":
          if (rs[RSTYLE.STRIKETHROUGH] == null || !!rs[RSTYLE.STRIKETHROUGH] !== !!expected) {
            return false;
          }
          break;
        case "superscript":
          if (rs[RSTYLE.SUPERSCRIPT] == null || !!rs[RSTYLE.SUPERSCRIPT] !== !!expected) {
            return false;
          }
          break;
        case "subscript":
          if (rs[RSTYLE.SUBSCRIPT] == null || !!rs[RSTYLE.SUBSCRIPT] !== !!expected) {
            return false;
          }
          break;
        // run 级别忽略 paragraph 专属 filter
        case "alignment":
        case "styleName":
        case "lineSpacing":
        case "regexFlags":
          break;
        default:
          break;
      }
    }
    return true;
  }

  /**
   * 检查 paragraph 是否匹配 filters
   * @param {Object} para - 段落对象 {pStyle, runs, position, ...}
   * @param {Object} filters - 筛选条件
   * @returns {boolean}
   */
  function matchParagraphFilters(para, filters, styles) {
    const ps = styleValues(para.pStyle, styles);
    if (typeof para.pStyle === "string" && !ps.length &&
        ("alignment" in filters || "styleName" in filters || "lineSpacing" in filters)) return false;
    const paraRegex = buildRegex(filters.regex, filters.regexFlags);
    const runFilters = {};

    for (const [key, expected] of Object.entries(filters)) {
      switch (key) {
        case "text": {
          const paraText = getFieldValue(para, "text").toLowerCase();
          if (!paraText.includes(String(expected).toLowerCase())) {
            return false;
          }
          break;
        }
        case "regex": {
          if (!paraRegex) {
            return false;
          }
          paraRegex.lastIndex = 0;
          const paraText = getFieldValue(para, "text");
          if (!paraRegex.test(paraText)) {
            return false;
          }
          break;
        }
        case "regexFlags":
          break;
        case "alignment":
          if ((ps[PSTYLE.ALIGNMENT] || "left").toLowerCase() !== String(expected).toLowerCase()) {
            return false;
          }
          break;
        case "styleName": {
          const sn = (ps[PSTYLE.STYLE_NAME] || "").toLowerCase();
          if (!sn.includes(String(expected).toLowerCase())) {
            return false;
          }
          break;
        }
        case "lineSpacing":
          if (!matchNumber(ps[PSTYLE.LINE_SPACING] || 0, expected)) {
            return false;
          }
          break;
        // 文本条件匹配整段，所有字符格式条件必须由同一个文本块满足。
        case "fontName":
        case "fontSize":
        case "bold":
        case "italic":
        case "underline":
        case "color":
        case "highlight":
        case "strikethrough":
        case "superscript":
        case "subscript":
          runFilters[key] = expected;
          break;
        default:
          break;
      }
    }
    return !Object.keys(runFilters).length ||
      (para.runs || []).some(run => getRunText(run) && matchRunFilters(run, runFilters, styles));
  }

  /**
   * 执行样式查询（Style Query DSL 执行器）
   *
   * 用于按样式条件（字体、颜色、粗体等）搜索文档内容。
   *
   * @param {Object} docJson - 完整文档 JSON
   * @param {Object} queryDSL - Query DSL 对象
   *   {
   *     type: "run" | "paragraph",
   *     filters: { color: "#FF0000", bold: true, fontSize: {gt: 14}, text: "xxx", ... }
   *   }
   * @returns {Object} { matches: [...], matchCount: number }
   */
  function executeStyleQuery(docJson, queryDSL) {
    const paragraphs = collectSearchableParagraphs(docJson);
    const { type = "run", filters = {} } = queryDSL;

    if (!paragraphs.length || !Object.keys(filters).length) {
      return { matches: [], matchCount: 0 };
    }

    const matches = [];
    const MAX_MATCHES = 100; // 限制最大返回数量

    if (type === "run" && !isPlainTextSearch(filters)) {
      // Run 级别搜索：遍历每个段落的每个 run
      for (let pi = 0; pi < paragraphs.length && matches.length < MAX_MATCHES; pi++) {
        const para = paragraphs[pi];
        if (!para.runs || para.runs.length === 0) {
          continue;
        }

        const runs = para.runs || [];
        for (let ri = 0; ri < runs.length && matches.length < MAX_MATCHES; ri++) {
          const run = runs[ri];
          const text = getRunText(run);
          if (!text) {
            continue;
          }

          if (matchRunFilters(run, filters, docJson.styles)) {
            const paraIndex = Number.isInteger(para?.paraIndex) ? para.paraIndex : pi;
            const paraID = normalizeParaId(para?.paraID);

            matches.push({
              text,
              paragraphIndex: paraIndex,
              paragraphId: paraID,
              rStyle: run.rStyle || [],
            });
          }
        }
      }
    } else if (type === "paragraph" || isPlainTextSearch(filters)) {
      // Paragraph 级别搜索
      for (let pi = 0; pi < paragraphs.length && matches.length < MAX_MATCHES; pi++) {
        const para = paragraphs[pi];
        if (!para.runs || para.runs.length === 0) {
          continue;
        }

        if (matchParagraphFilters(para, filters, docJson.styles)) {
          const paraIndex = Number.isInteger(para?.paraIndex) ? para.paraIndex : pi;
          const paraID = normalizeParaId(para?.paraID);
          const paraText = getFieldValue(para, "text");

          matches.push({
            text: paraText.substring(0, 200), // 截断过长文本
            paragraphIndex: paraIndex,
            paragraphId: paraID,
            pStyle: para.pStyle || [],
          });
        }
      }
    }

    return {
      matches,
      matchCount: matches.length,
    };
  }

  return { executeQuery, generateSummary, executeStyleQuery };
}
