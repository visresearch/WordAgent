"""Document and query schemas used by agent tools."""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


MarginCm = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
GenerationInsertScope = Literal["after_paragraph", "after_table"]


class PageMarginsCm(BaseModel):
    """The page margins to set, in centimeters."""

    model_config = ConfigDict(extra="forbid")
    top: MarginCm | None = None
    bottom: MarginCm | None = None
    left: MarginCm | None = None
    right: MarginCm | None = None

    @model_validator(mode="after")
    def require_a_side(self):
        if not self.model_dump(exclude_none=True):
            raise ValueError("Provide at least one page margin.")
        return self


class Run(BaseModel):
    """A run can contain text, a native WPS equation, or an image.

    Text run: {text: "...", rStyle: "..."}  (has text field)
    Formula run: {formula: "..."}  (LaTeX source)
    Image run: {url: "...", width: 380, ...}  (no text field)
    """

    # Text run fields (if text is present, this is a text run)
    text: str | None = Field(
        default=None,
        description=(
            "Text content (omit for formula or image runs). "
            "For quoted phrases inside text, use Chinese quotation marks such as “...” or 「...」; "
            "do not put raw ASCII double quote characters inside text."
        ),
    )
    rStyle: str | None = Field(
        default=None,
        description='Character style reference ID, e.g. "rS_1", mapped to document.styles["rS_1"]',
    )
    formula: str | None = Field(
        default=None,
        description=(
            "LaTeX source for one editable equation in WPS Writer, without surrounding dollar signs. "
            'Use a dedicated run, for example {"formula": "x^{2}"}; omit text and url.'
        ),
    )
    # Image run fields (if text is absent, this is an image run)
    url: str | None = Field(
        default=None,
        description="Image URL or local file path (supports http/https/file URL/absolute path/relative path)",
    )
    width: float | None = Field(default=None, description="Image width in points")
    height: float | None = Field(default=None, description="Image height in points")
    left: float | None = Field(default=None, description="Floating image left position")
    top: float | None = Field(default=None, description="Floating image top position")
    wrapType: str | None = Field(
        default=None,
        description="Floating wrap type: inline/topBottom/square/none/tight/through/behindText/inFrontOfText",
    )
    altText: str | None = Field(default=None, description="Alternative text")
    altTextTitle: str | None = Field(default=None, description="Word picture title, separate from altText")  # noqa: N815

    @model_validator(mode="before")
    @classmethod
    def reject_unreadable_formula(cls, data):
        if isinstance(data, dict) and data.get("formulaError") is not None:
            raise ValueError("A formulaError marks an unreadable equation and cannot be used in a write run")
        return data

    @model_validator(mode="after")
    def validate_content(self):
        if self.formula is not None:
            if not self.formula.strip():
                raise ValueError("formula requires non-empty LaTeX source")
            if self.text is not None or self.url is not None:
                raise ValueError("A formula run cannot also contain text or an image URL")
        if self.url is not None:
            if not self.url.strip():
                raise ValueError("An image run requires a non-empty URL or file path")
            if self.text:
                raise ValueError("Use separate runs for text and an image URL")
            # Some clients send an empty text placeholder alongside the URL.
            # Normalize it before image preparation, counting, and MCP serialization.
            self.text = None
        return self


class Paragraph(BaseModel):
    """A paragraph. Each line should be a separate paragraph; do not use \\n in run text."""

    pStyle: str = Field(
        description=(
            'Paragraph style reference ID, e.g. "pS_1", mapped to document.styles["pS_1"]. '
            "Required and non-empty for every paragraph, including blank paragraphs whose runs array is empty."
        )
    )
    runs: list[Run] = Field(
        description="Array of runs. A paragraph can contain multiple runs with different formatting."
        " Use {text:'...', rStyle:'...'}, {formula:'LaTeX source'} (WPS), or {url:'...', width:...}."
        " Do not use \\n for line breaks in text; create new paragraphs instead."
        " Use an empty array for blank paragraphs.",
        default_factory=list,
    )

    @model_validator(mode="after")
    def validate_paragraph_style(self):
        """Every paragraph, including a blank one, must reference a paragraph style."""
        if not self.pStyle.strip():
            raise ValueError("Every paragraph requires a non-empty pStyle, including paragraphs with runs=[]")
        return self


class CellParagraph(BaseModel):
    """A paragraph inside a table cell."""

    text: str = Field(
        description=(
            "Paragraph text (optional; typically the concatenation of run texts). "
            "Use Chinese quotation marks such as “...” or 「...」 instead of raw ASCII double quotes."
        ),
        default="",
    )
    pStyle: str = Field(description='Required non-empty paragraph style reference ID, e.g. "pS_1"')
    rStyle: str | None = Field(
        default=None,
        description=(
            "Compact-form character style reference used when runs is empty, e.g. 'rS_1'. "
            "For mixed formatting, use runs instead."
        ),
    )
    runs: list[Run] = Field(
        description="Array of runs. Use a separate formula run with LaTeX source for each WPS equation.",
        default_factory=list,
    )

    @model_validator(mode="after")
    def validate_paragraph_style(self):
        if not self.pStyle.strip():
            raise ValueError("Every table-cell paragraph requires a non-empty pStyle")
        return self


class Cell(BaseModel):
    """Table cell.

    Two modes are supported:
    1. Simple mode: use text + cStyle (single-paragraph plain text; font via rStyle)
    2. Multi-paragraph mode: use paragraphs + cStyle (multiple styled paragraphs inside one cell)
    Multi-paragraph mode is preferred for precise style preservation.
    """

    text: str = Field(
        description=(
            "Cell text (required in simple mode; may be empty in multi-paragraph mode). "
            "Use Chinese quotation marks such as “...” or 「...」 instead of raw ASCII double quotes."
        ),
        default="",
    )
    paragraphs: list[CellParagraph] | None = Field(
        default=None,
        description="Array of paragraphs inside the cell (multi-paragraph mode)."
        " Each paragraph has independent pStyle and runs."
        " If this field is provided, text is ignored.",
    )
    rStyle: str | None = Field(
        default=None,
        description='Cell-level character style reference ID for simple mode, e.g. "rS_1".'
        " In multi-paragraph mode, each run controls style via its own rStyle; this field can be omitted.",
    )
    cStyle: str = Field(description='Cell style reference ID, e.g. "cS_1", mapped to document.styles["cS_1"]')


class Table(BaseModel):
    """Table schema with rows, columns, cells, style, and optional width/height controls."""

    rows: int = Field(description="Number of rows")
    columns: int = Field(description="Number of columns")
    cells: list[list[Cell]] = Field(description="2D cell array, indexed as cells[row][col]")
    tStyle: str = Field(description='Table style reference ID, e.g. "tS_1", mapped to document.styles["tS_1"]')
    columnWidths: list[float] | None = Field(
        default=None,
        description="Column widths in points; length must equal columns."
        " If omitted, frontend auto-distributes width. Example: [120, 280].",
    )
    rowHeights: list[float] | None = Field(
        default=None,
        description="Row heights in points, from top to bottom; length must equal rows."
        " Example: [40, 40]. If omitted, height is content-driven.",
    )
    rowHeightRules: list[Literal[0, 1, 2]] | None = Field(
        default=None,
        description="Per-row height rules, from top to bottom; length must equal rows."
        " 0=auto, 1=at least, 2=exact. Defaults to 1 for a supplied height. Example: [1, 2].",
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_row_heights(cls, data):
        """Accept old saved documents, but advertise and emit only flat arrays."""
        if isinstance(data, dict):
            heights = data.get("rowHeights")
            if heights and all(isinstance(item, (list, tuple)) and len(item) == 2 for item in heights):
                data = {**data, "rowHeights": [item[0] for item in heights]}
                if data.get("rowHeightRules") is None:
                    data["rowHeightRules"] = [item[1] for item in heights]
        return data

    @model_validator(mode="after")
    def validate_row_dimensions(self):
        if self.rowHeights is not None:
            if len(self.rowHeights) != self.rows:
                raise ValueError("rowHeights length must equal rows")
            if any(not math.isfinite(height) or height < 0 for height in self.rowHeights):
                raise ValueError("rowHeights must contain finite, non-negative heights in points")
        if self.rowHeightRules is not None:
            if len(self.rowHeightRules) != self.rows:
                raise ValueError("rowHeightRules length must equal rows")
            if self.rowHeights is None:
                raise ValueError("rowHeightRules requires rowHeights")
        return self


class TableBlock(BaseModel):
    """A table block rendered at its exact position in the ordered paragraphs array."""

    tables: list[Table] = Field(
        description="One or more tables rendered here in list order",
        min_length=1,
    )


class DocumentOutput(BaseModel):
    """Document output schema whose paragraphs array is an ordered block stream."""

    paragraphs: list[Paragraph | TableBlock] = Field(
        description=(
            "Ordered content blocks. Each item is either a paragraph {pStyle, runs} or a table block "
            "{tables: [Table, ...]}. A table block is rendered exactly between its neighboring items."
        )
    )
    styles: dict[str, list] = Field(
        description="Style dictionary (required). Key is style ID (e.g. pS_1, rS_1, cS_1, tS_1); value is style array."
        " Must include all styles referenced by pStyle/rStyle/cStyle/tStyle.\n"
        "pStyle format: [alignment, lineSpacing, leftIndent, rightIndent, firstLineIndent, beforeSpacing, afterSpacing, styleName, lineSpacingRule]."
        " alignment: left/center/right/justify. lineSpacing and indents are points.\n"
        "rStyle format: [fontName, fontSize, bold, italic, underline, underlineColor, color, highlight, strikethrough, superscript, subscript]."
        " colors use #RRGGBB.\n"
        "cStyle format: [rowSpan, colSpan, alignment, verticalAlignment], where verticalAlignment: 0=top, 1=center, 2=bottom.\n"
        "tStyle format: [tableAlignment], where tableAlignment: 0=left, 1=center, 2=right."
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_ordered_blocks(cls, data):
        """Filter invalid items and preserve explicit table blocks."""
        if isinstance(data, dict) and "tables" in data:
            raise ValueError('Top-level "tables" is no longer supported; place {"tables": [...]} blocks in paragraphs')
        if isinstance(data, dict) and "paragraphs" in data:
            cleaned = []
            for block in data["paragraphs"]:
                if isinstance(block, (Paragraph, TableBlock)):
                    cleaned.append(block)
                elif isinstance(block, dict) and "tables" in block:
                    cleaned.append(TableBlock.model_validate(block))
                elif isinstance(block, dict) and "runs" in block:
                    cleaned.append(block)
            return {**data, "paragraphs": cleaned}
        return data

    @model_validator(mode="after")
    def validate_style_references(self):
        """Validate that all style references exist in styles dictionary."""
        style_keys = set(self.styles.keys())
        missing: set[str] = set()

        for block in self.paragraphs:
            if isinstance(block, Paragraph):
                if not block.pStyle:
                    raise ValueError("Every paragraph must use a defined non-empty pStyle, including blank paragraphs")
                if block.pStyle not in style_keys:
                    missing.add(block.pStyle)
                for run in block.runs:
                    if run.rStyle and run.rStyle not in style_keys:
                        missing.add(run.rStyle)
                continue

            for table in block.tables:
                if table.tStyle not in style_keys:
                    missing.add(table.tStyle)
                for row in table.cells:
                    for cell in row:
                        if cell.cStyle not in style_keys:
                            missing.add(cell.cStyle)
                        if cell.rStyle and cell.rStyle not in style_keys:
                            missing.add(cell.rStyle)
                        if cell.paragraphs:
                            for cp in cell.paragraphs:
                                if cp.pStyle not in style_keys:
                                    missing.add(cp.pStyle)
                                for run in cp.runs:
                                    if run.rStyle and run.rStyle not in style_keys:
                                        missing.add(run.rStyle)

        if missing:
            refs = ", ".join(sorted(missing))
            raise ValueError(f"Missing style definitions in styles: {refs}")
        return self

    @model_validator(mode="after")
    def validate_style_value_shapes(self):
        """Validate style values are primitive arrays with expected minimum lengths."""
        primitive_types = (str, int, float, bool)

        for style_id, style_value in self.styles.items():
            if not isinstance(style_value, list):
                raise ValueError(f"styles[{style_id}] must be an array, got {type(style_value).__name__}")

            for idx, item in enumerate(style_value):
                if not isinstance(item, primitive_types):
                    raise ValueError(
                        f"styles[{style_id}][{idx}] must be a primitive (str/int/float/bool), got {type(item).__name__}"
                    )

            if style_id.startswith("pS_") and len(style_value) < 9:
                raise ValueError(f"styles[{style_id}] must contain at least 9 items for paragraph style")
            if style_id.startswith("rS_") and len(style_value) < 11:
                raise ValueError(f"styles[{style_id}] must contain at least 11 items for run style")
            if style_id.startswith("cS_") and len(style_value) < 4:
                raise ValueError(f"styles[{style_id}] must contain at least 4 items for cell style")
            if style_id.startswith("tS_") and len(style_value) < 1:
                raise ValueError(f"styles[{style_id}] must contain at least 1 item for table style")

        return self


class RangeFilter(BaseModel):
    """Numeric range filter, used by fields such as fontSize and lineSpacing."""

    gt: float | None = Field(default=None, description="Greater than")
    lt: float | None = Field(default=None, description="Less than")
    gte: float | None = Field(default=None, description="Greater than or equal to")
    lte: float | None = Field(default=None, description="Less than or equal to")


class QueryFilter(BaseModel):
    """Query filters. All provided fields are combined with AND semantics."""

    # 文本匹配（统一使用正则）
    regex: str | None = Field(
        default=None,
        description="Regex for text matching (run-level matches run.text; paragraph-level matches concatenated paragraph text)",
    )
    regexFlags: str | None = Field(
        default="i",
        description="Regex flags, e.g. i (ignore case), m (multiline), s (dotall). Example: 'im'",
    )

    # Run 级别样式（type=run 时直接匹配；type=paragraph 时检查段落中是否存在匹配的 run）
    fontName: str | None = Field(
        default=None, description="Font name, exact match, e.g. 'SimSun', 'KaiTi', 'Times New Roman'"
    )
    fontSize: float | RangeFilter | None = Field(
        default=None,
        description="Font size. Exact value (e.g. 14) or range (e.g. {gt: 14}, {gte: 14, lte: 18})",
    )
    bold: bool | None = Field(default=None, description="Bold")
    italic: bool | None = Field(default=None, description="Italic")
    underline: int | None = Field(
        default=None, description="Underline: 0=none, 1=single, 3=double, 4=dashed, 6=thick, 11=wave"
    )
    color: str | None = Field(default=None, description="Text color in #RRGGBB format, e.g. '#FF0000'")
    highlight: int | None = Field(
        default=None,
        description="Highlight color index: 0=none, 1=black, 2=blue, 3=cyan-green, 4=bright green, 5=pink, 6=red, 7=yellow",
    )
    strikethrough: bool | None = Field(default=None, description="Strikethrough")
    superscript: bool | None = Field(default=None, description="Superscript")
    subscript: bool | None = Field(default=None, description="Subscript")

    # Paragraph 级别样式（仅 type=paragraph 时有效）
    alignment: str | None = Field(default=None, description="Paragraph alignment: left/center/right/justify")
    styleName: str | None = Field(
        default=None,
        description="Paragraph style name (contains match), e.g. 'Heading' can match 'Heading 1' and 'Heading 2'",
    )
    lineSpacing: float | RangeFilter | None = Field(
        default=None,
        description="Line spacing in points. Single=12, 1.5x=18, double=24. Exact value or range supported.",
    )


class DocumentQuery(BaseModel):
    """Document query DSL."""

    type: Literal["run", "paragraph"] = Field(
        default="run",
        description="Search granularity: run (text run level) or paragraph (paragraph level)",
    )
    filters: QueryFilter = Field(description="Filter set; provided fields are combined with AND semantics")
