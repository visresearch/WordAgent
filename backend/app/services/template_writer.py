"""Write an independent DOCX using selected blocks from an archived original."""

import itertools
import re
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pydantic import BaseModel, Field

from app.services import templates, word_sections as ws


class TemplateBlock(BaseModel):
    source: int = Field(ge=0, description="Zero-based native block index from the layout catalog.")
    through: int | None = Field(default=None, ge=0, description="Inclusive end for an unchanged range.")
    texts: list[str | None] | None = Field(default=None, description=(
        "New text for each paragraph of this block, in XML order (including table cells). "
        "Use null to keep a paragraph. Omit to retain the whole block including its pictures."
    ))


def _body_blocks(doc):
    return [e for e in doc.element.body if e.tag != qn("w:sectPr")]


def _paragraphs(block):
    return list(block.iter(qn("w:p")))


def _text_nodes(paragraph):
    return [node for node in paragraph.iter(qn("w:t"))
            if next(node.iterancestors(qn("w:p")), None) is paragraph]


def _replace_text(paragraph, text):
    nodes = _text_nodes(paragraph)
    if not nodes:
        if not text:
            return
        run = OxmlElement("w:r")
        node = OxmlElement("w:t")
        run.append(node)
        paragraph.append(run)
        nodes = [node]
    # Keep the original runs, including separate East Asian and Latin typography.
    # For mixed scripts reuse a styled run from the corresponding original text.
    old = [n.text or "" for n in nodes]
    if "".join(old) == text:
        return
    latin = re.compile(r"[A-Za-z0-9]")
    cjk = re.compile(r"[\u3400-\u9fff]")
    def kind(t):
        if cjk.search(t):
            return "cjk"
        if latin.search(t):
            return "latin"
        return ""
    exemplars = {}
    for node, value in zip(nodes, old, strict=True):
        if kind(value):
            exemplars.setdefault(kind(value), node)
    for n in nodes:
        n.text = ""
    # For simple paragraphs leave fields, bookmarks, breaks and drawings intact.
    first = nodes[0]
    if len(exemplars) < 2 or any(n.getparent().getparent() is not paragraph for n in nodes):
        first.text = text
        first.set(qn("xml:space"), "preserve")
        return
    previous = first.getparent()
    for kind_key, group in itertools.groupby(text, lambda c: "latin" if ord(c) < 128 else "cjk"):
        sample = exemplars.get(kind_key, first).getparent()
        run = OxmlElement("w:r")
        props = sample.find(qn("w:rPr"))
        if props is not None:
            run.append(deepcopy(props))
        node = OxmlElement("w:t")
        node.text = "".join(group)
        node.set(qn("xml:space"), "preserve")
        run.append(node)
        previous.addnext(run)
        previous = run


def _open_original(template_id: UUID):
    source = templates.get_template_original(template_id)
    if source.suffix != ".docx":
        raise ValueError("请先在 Word 或 WPS 中将此模板另存为 DOCX 并重新归档。")
    return templates.open_native_document(source)


def native_layout(template_id: UUID) -> list[str]:
    doc = _open_original(template_id)
    lines = []
    for i, (block, owner) in enumerate(zip(_body_blocks(doc), ws.section_sources(doc), strict=True)):
        labels = [block.tag.split("}")[-1], f"section {owner + 1}"]
        if next(block.iter(qn("w:sectPr")), None) is not None:
            labels.append("section break")
        for drawing in block.iter(qn("a:blip")):
            rid = drawing.get(qn("r:embed"))
            if rid in doc.part.related_parts:
                labels.append(Path(doc.part.related_parts[rid].partname).name)
        summary = ["".join(n.text or "" for n in _text_nodes(p))[:75] for p in _paragraphs(block)]
        lines.append(f"{i} [{' '.join(labels)}] " + " | ".join(summary))
    return lines


def snapshot_range(template_id: UUID, start: int, count: int) -> dict:
    snapshot = templates.read_snapshot(template_id)
    blocks = snapshot["paragraphs"]
    if start < 0 or start >= max(1, len(blocks)) or not 1 <= count <= 40:
        raise ValueError("Select a valid starting block and 1–40 snapshot blocks")
    selected = blocks[start:start + count]
    used = set()
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key.endswith("Style") and isinstance(item, str):
                    used.add(item)
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(selected)
    return {"start": start, "total": len(blocks), "paragraphs": selected,
            "styles": {k: v for k, v in snapshot.get("styles", {}).items() if k in used},
            **{k: v for k, v in snapshot.items() if k not in ("paragraphs", "styles")}}


def _repair_static_total(paragraph, fields, literal, scope):
    if not any(re.match(r"PAGE\b", f["code"], re.I) for f in fields):
        return
    # Mask field results, including numbers inside nested fields.
    spans, pieces, offset = [], [], 0
    plain = set(literal)
    for node in _text_nodes(paragraph):
        value = (node.text or "") if node in plain else "\ufffc"
        spans.append((offset, offset + len(value), node))
        pieces.append(value)
        offset += len(value)
    pattern = r"(?:共\s*(\d+)(?=\s*页)|\bof\s+(\d+)(?=\s*(?:pages?\b|$)))"
    for match in reversed(list(re.finditer(pattern, "".join(pieces), re.I))):
        start, end = match.span(match.lastindex)
        for left, right, node in spans:
            if not left <= start < right:
                continue
            run = node.getparent()
            if run.tag != qn("w:r") or run.getparent() is not paragraph:
                break
            affected = [(a, b, n) for a, b, n in spans if a < end and b > start]
            if any(n.getparent().tag != qn("w:r") or n.getparent().getparent() is not paragraph for _, _, n in affected):
                break
            for a, b, following in affected[1:]:
                following.text = (following.text or "")[min(b, end) - a:]
            value = node.text or ""
            field = OxmlElement("w:fldSimple")
            field.set(qn("w:instr"), f" {scope} ")
            field.set(qn("w:dirty"), "true")
            middle, tail = OxmlElement("w:r"), OxmlElement("w:r")
            for new_run, content in ((middle, "1"), (tail, value[end-left:])):
                if run.rPr is not None:
                    new_run.append(deepcopy(run.rPr))
                text = deepcopy(node)
                text.text = content
                text.set(qn("xml:space"), "preserve")
                new_run.append(text)
            field.append(middle)
            for sibling in list(node.itersiblings()):
                tail.append(sibling)
            node.text = value[:start-left]
            node.set(qn("xml:space"), "preserve")
            run.addnext(tail)
            run.addnext(field)
            break


def _replace_running_title(p, literal, replacements):
    # Match across formatting runs, but never across a field result or another paragraph.
    plain, spans, pieces, offset = set(literal), [], [], 0
    for n in _text_nodes(p):
        value = (n.text or "") if n in plain else "\ufffc"
        spans.append((offset, offset + len(value), n))
        pieces.append(value)
        offset += len(value)
    line = "".join(pieces)
    candidates = [old for old in replacements if old in line and
                  (old == line.strip() or len(old) >= 4 or re.search(r"(?:题名|题目|标题|title)\s*[：:]\s*", line, re.I))]
    if not candidates:
        return
    pattern = "|".join(re.escape(old) for old in sorted(candidates, key=len, reverse=True))
    for match in reversed(list(re.finditer(pattern, line))):
        for a, b, n in spans:
            if a >= match.end() or b <= match.start() or n not in plain:
                continue
            value = n.text or ""
            prefix = value[:max(0, match.start() - a)]
            inserted = replacements[match.group()] if a <= match.start() < b else ""
            n.text = prefix + inserted + value[max(0, match.end() - a):]
            n.set(qn("xml:space"), "preserve")


def _refresh_running_fields(doc, title, replacements, scopes):
    bookmarks = {e.get(qn("w:name"), "").casefold() for e in doc.element.body.iter(qn("w:bookmarkStart"))}
    for rid, rel in doc.part.rels.items():
        if rel.reltype not in (RT.HEADER, RT.FOOTER):
            continue
        for p in rel.target_part.element.iter(qn("w:p")):
            fields, literal = ws.paragraph_fields(p)
            for f in fields:
                dangling = "title" not in bookmarks and re.fullmatch(r'REF\s+"?title"?(?:\s+\\.*)?', f["code"], re.I)
                if not dangling and not re.match(r"TITLE\b", f["code"], re.I):
                    continue
                if "simple" in f:
                    field = f["simple"]
                    if dangling:
                        field.set(qn("w:instr"), " TITLE ")
                    cached = list(field.iter(qn("w:t")))
                else:
                    if dangling:
                        for i, node in enumerate(f["codes"]):
                            node.text = " TITLE " if i == 0 else ""
                    cached = f["result"]
                for i, node in enumerate(cached):
                    node.text = title if i == 0 else ""
            if rel.reltype == RT.HEADER:
                _replace_running_title(p, literal, replacements)
            if rel.reltype == RT.FOOTER:
                _repair_static_total(p, fields, literal, scopes.get(rid, "NUMPAGES"))
    settings = doc.settings.element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")


def compose_document(template_id: UUID, title: str, blocks: list[TemplateBlock],
                     section_settings: list[ws.SectionEdit] | None = None) -> dict:
    doc = _open_original(template_id)
    originals = _body_blocks(doc)
    body = doc.element.body
    owners = ws.section_sources(doc)
    sects = [s._sectPr for s in doc.sections]
    effective = ws.effective_references(sects)
    scopes = {}
    # With a literal total, assume document-wide numbering unless a later section
    # explicitly restarts. A user-supplied field in section_settings overrides this inference.
    for sect in sects[1:]:
        page = sect.find(qn("w:pgNumType"))
        for (kind, _), rid in ws.references(sect).items():
            if kind == "footer" and page is not None and page.get(qn("w:start")) is not None:
                scopes[rid] = "SECTIONPAGES"
    replacements = {}
    for element in list(body):
        body.remove(element)
    groups = []
    total = 0
    for spec in blocks:
        end = spec.through if spec.through is not None else spec.source
        total += end - spec.source + 1
        if not 0 <= spec.source <= end < len(originals) or total > 4096:
            raise ValueError("Invalid native layout range or too many output blocks")
        if spec.texts is not None and end != spec.source:
            raise ValueError("Replace text one native block at a time")
        for index in range(spec.source, end + 1):
            owner = owners[index]
            if not groups or groups[-1][0] != owner:
                groups.append((owner, []))
            block = deepcopy(originals[index])
            if block.tag == qn("w:p") and block.pPr is not None and block.pPr.sectPr is not None:
                block.pPr.remove(block.pPr.sectPr)
            if spec.texts is not None:
                paragraphs = _paragraphs(block)
                if len(paragraphs) != len(spec.texts):
                    raise ValueError(f"Block {spec.source} needs {len(paragraphs)} paragraph values")
                for p, new in zip(paragraphs, spec.texts, strict=True):
                    if new is not None:
                        old = "".join(n.text or "" for n in _text_nodes(p)).strip()
                        if old and new.strip() and old != new.strip():
                            replacements.setdefault(old, set()).add(new.strip())
                        _replace_text(p, new)
            groups[-1][1].append(block)
    if not total:
        raise ValueError("Select at least one template block")
    previous = None
    for i, (owner, elements) in enumerate(groups):
        body.extend(elements)
        sect = ws.mapped_section(doc, sects[owner], owner, previous, effective)
        if i == len(groups) - 1:
            body.append(sect)
        else:
            anchor = elements[-1]
            if anchor.tag != qn("w:p"):
                anchor = OxmlElement("w:p")
                body.append(anchor)
            anchor.get_or_add_pPr().append(sect)
        previous = owner
    # Check each rebuilt section against its own source before title/number overrides.
    mapped = [s._sectPr for s in doc.sections]
    if len(mapped) != len(groups):
        raise ValueError("Output section boundaries do not match the selected blocks")
    for (owner, _), actual, refs in zip(groups, mapped, ws.effective_references(mapped), strict=True):
        for tag in ("w:titlePg", "w:type", "w:pgNumType", "w:pgMar", "w:pgSz"):
            source_node, target_node = sects[owner].find(qn(tag)), actual.find(qn(tag))
            if ((source_node is None) != (target_node is None) or
                    source_node is not None and source_node.attrib != target_node.attrib):
                raise ValueError(f"Output layout differs from source section {owner + 1}")
        for key, rid in refs.items():
            source_rid = effective[owner].get(key)
            if rid != source_rid and (source_rid or next(doc.part.related_parts[rid].element.iter(qn("w:r")), None) is not None):
                raise ValueError(f"Incorrect header/footer mapping for source section {owner + 1}")
        if effective[owner].keys() - refs.keys():
            raise ValueError(f"Missing header/footer from source section {owner + 1}")
    # Repeated exemplars must not create duplicate bookmark or drawing identities.
    starts, ends = {}, {}
    for tag, markers in (("w:bookmarkStart", starts), ("w:bookmarkEnd", ends)):
        for el in body.iter(qn(tag)):
            markers.setdefault(el.get(qn("w:id")), []).append(el)
    for ident in starts.keys() | ends.keys():
        valid = bool(starts.get(ident) and ends.get(ident))
        for group in (starts, ends):
            for el in group.get(ident, [])[int(valid):]:
                el.getparent().remove(el)
    seen_ids = set()
    for paragraph in body.iter(qn("w:p")):
        ident = paragraph.get(qn("w14:paraId"))
        if ident in seen_ids:
            ident = uuid4().hex[:8].upper()
            paragraph.set(qn("w14:paraId"), ident)
        if ident:
            seen_ids.add(ident)
    for i, el in enumerate(body.iter(qn("wp:docPr")), 1):
        el.set("id", str(i))
    titles = {old: next(iter(values)) for old, values in replacements.items() if len(values) == 1}
    if doc.core_properties.title.strip():
        titles[doc.core_properties.title.strip()] = title
    ws.drop_unused_stories(doc)
    _refresh_running_fields(doc, title, titles, scopes)
    ws.apply_section_edits(doc, section_settings or [], title)
    ws.drop_unused_stories(doc)
    expected = ws.describe_sections(doc)
    # Drop body images no longer referenced by the output (headers have their own relationships).
    referenced = {value for el in body.iter() for key, value in el.attrib.items()
                  if key in (qn("r:embed"), qn("r:link"), qn("r:id"))}
    for rid, rel in list(doc.part.rels.items()):
        if rel.reltype == RT.IMAGE and rid not in referenced:
            del doc.part.rels[rid]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:100] or "Document"
    if name.startswith("~$"):
        name = "_" + name
    root = templates.get_wence_project_dir() / "documents"
    root.mkdir(exist_ok=True)
    output_id = uuid4()
    with TemporaryDirectory(dir=root) as stage:
        folder = Path(stage) / "output"
        folder.mkdir()
        doc.core_properties.title = title
        doc.save(folder / f"{name}.docx")
        if ws.describe_sections(Document(folder / f"{name}.docx")) != expected:
            raise ValueError("Saved section layout could not be verified")
        folder.rename(root / output_id.hex)
    return {"id": str(output_id), "name": f"{name}.docx", "sourceSections": [owner + 1 for owner, _ in groups],
            "path": f"documents/{output_id.hex}/{name}.docx"}


def generated_file(output_id: UUID) -> Path:
    folder = templates.get_wence_project_dir().resolve() / "documents" / output_id.hex
    # Both editors place a lock file beside an open document, also ending in .docx.
    matches = [p for p in folder.glob("*.docx") if not p.name.startswith((".~", "~$"))]
    if len(matches) != 1 or matches[0].resolve() != matches[0] or not matches[0].is_file():
        raise FileNotFoundError("Document not found")
    return matches[0]
