"""Section layout shared by the template archive, writer and live Word add-in."""

import re
from copy import deepcopy
from typing import Literal

from docx.text.paragraph import Paragraph
from docx.enum.section import WD_HEADER_FOOTER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from pydantic import BaseModel, ConfigDict, Field, model_validator

KINDS = ("header", "footer")
VARIANTS = {"default": WD_HEADER_FOOTER.PRIMARY, "first": WD_HEADER_FOOTER.FIRST_PAGE,
            "even": WD_HEADER_FOOTER.EVEN_PAGE}


class LayoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StoryEdit(LayoutInput):
    kind: Literal["header", "footer"]
    variant: Literal["default", "first", "even"] = "default"
    linkedToPrevious: bool | None = None
    alignment: Literal["left", "center", "right"] | None = None
    text: str | None = Field(default=None, max_length=4096, description=(
        "Replace the complete story with this single paragraph. Tokens {PAGE}, {NUMPAGES}, "
        "{SECTIONPAGES}, {TITLE} insert native fields. Empty string clears. Omit to retain all contents."
    ))

    @model_validator(mode="after")
    def check_edit(self):
        if self.linkedToPrevious and (self.text is not None or self.alignment):
            raise ValueError("An inherited story cannot have local edits")
        if self.text is not None and any(x in self.text for x in ('\r', '\n', '\x00')):
            raise ValueError("Header/footer text must be a single paragraph")
        return self


class SectionEdit(LayoutInput):
    section: int = Field(ge=1, description="One-based section index in the resulting document.")
    differentFirstPage: bool | None = None
    evenAndOddHeaders: bool | None = Field(None, description="Document-wide odd/even switch.")
    pageFormat: Literal["decimal", "upperRoman", "lowerRoman", "upperLetter", "lowerLetter"] | None = None
    pageStart: int | Literal["continue"] | None = Field(None, description="Start at this number, or continue numbering.")
    stories: list[StoryEdit] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def check_edit(self):
        if isinstance(self.pageStart, int) and not 0 <= self.pageStart <= 32767:
            raise ValueError("pageStart must be 0–32767")
        if len({(s.kind, s.variant) for s in self.stories}) != len(self.stories):
            raise ValueError("Duplicate story edits")
        if self.section == 1 and any(s.linkedToPrevious for s in self.stories):
            raise ValueError("The first section has no previous section")
        return self


def local_nodes(paragraph):
    return (n for n in paragraph.iterdescendants() if next(n.iterancestors(qn("w:p")), None) is paragraph)


def paragraph_fields(p):
    """Return instruction/result nodes by field, and text outside any field."""
    stack, fields, literal = [], [], []
    for node in local_nodes(p):
        if node.tag == qn("w:fldSimple"):
            fields.append({"simple": node, "codes": [], "result": [], "code": node.get(qn("w:instr"), "").strip()})
        elif node.tag == qn("w:fldChar"):
            stage = node.get(qn("w:fldCharType"))
            if stage == "begin":
                frame = {"codes": [], "result": [], "inResult": False}
                stack.append(frame)
            elif stage == "separate" and stack:
                stack[-1]["inResult"] = True
            elif stage == "end" and stack:
                frame = stack.pop()
                frame["code"] = "".join(n.text or "" for n in frame["codes"]).strip()
                fields.append(frame)
        elif node.tag == qn("w:instrText") and stack and not stack[-1]["inResult"]:
            stack[-1]["codes"].append(node)
        elif node.tag == qn("w:t"):
            if next(node.iterancestors(qn("w:fldSimple")), None) is not None:
                continue
            if not stack:
                literal.append(node)
            elif stack[-1]["inResult"]:
                stack[-1]["result"].append(node)
    return fields, literal


def section_sources(doc):
    """Identify the section owning each top-level body block, including its terminating paragraph."""
    ids, index = [], 0
    for block in doc.element.body:
        if block.tag == qn("w:sectPr"):
            continue
        ids.append(index)
        if block.tag == qn("w:p") and block.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None:
            index += 1
    return ids


def references(sect):
    return {(kind, el.get(qn("w:type"))): el.get(qn("r:id")) for kind in KINDS
            for el in sect.findall(qn(f"w:{kind}Reference"))}


def effective_references(sects):
    effective, current = [], {}
    for sect in sects:
        current = {**current, **references(sect)}
        effective.append(current)
    return effective


def set_reference(sect, kind, variant, rid):
    idx = VARIANTS[variant]
    element = getattr(sect, f"get_{kind}Reference")(idx)
    if element is None:
        getattr(sect, f"add_{kind}Reference")(idx, rid)
    else:
        element.set(qn("r:id"), rid)


def new_story(doc, kind, previous=None):
    part, rid = getattr(doc.part, f"add_{kind}_part")()
    if previous is not None:
        # Drawings and hyperlinks in an inherited story use relationships local to its part.
        part.element[:] = [deepcopy(child) for child in previous.element]
        for rel in previous.rels.values():
            target = rel.target_ref if rel.is_external else rel.target_part
            part.rels.add_relationship(rel.reltype, target, rel.rId, rel.is_external)
    return part, rid


def mapped_section(doc, original, source_index, previous_source, effective):
    sect = deepcopy(original)
    explicit = references(sect)
    for kind in KINDS:
        for variant in VARIANTS:
            key = (kind, variant)
            if key in explicit:
                continue
            desired = effective[source_index].get(key)
            prior = effective[previous_source].get(key) if previous_source is not None else None
            if desired != prior:
                if desired is None:
                    _, desired = new_story(doc, kind)
                set_reference(sect, kind, variant, desired)
    return sect


def story_description(part):
    paragraphs = []
    for p in part.element.iter(qn("w:p")):
        fields, _ = paragraph_fields(p)
        nodes = list(local_nodes(p))
        alignment = p.find(f"{qn('w:pPr')}/{qn('w:jc')}")
        paragraphs.append({
            "text": "".join(n.text or "" for n in nodes if n.tag == qn("w:t")),
            "fields": [f["code"] for f in fields],
            "alignment": alignment.get(qn("w:val")) if alignment is not None else None,
        })
    return {"paragraphs": paragraphs, "images": [r.target_ref for r in part.rels.values() if r.reltype == RT.IMAGE]}


def describe_sections(doc):
    entries, owners, parts = [], {}, {}
    bounds = {}
    for index, owner in enumerate(section_sources(doc)):
        if owner not in bounds:
            bounds[owner] = {"firstBlock": index}
        bounds[owner]["lastBlock"] = index
    for number, section in enumerate(doc.sections, 1):
        sect = section._sectPr
        direct = references(sect)
        page = sect.find(qn("w:pgNumType"))
        entry = {"section": number, **bounds.get(number - 1, {}), "differentFirstPage": section.different_first_page_header_footer,
                 "pageFormat": page.get(qn("w:fmt"), "decimal") if page is not None else "decimal",
                 "pageStart": int(page.get(qn("w:start"))) if page is not None and page.get(qn("w:start")) else "continue"}
        for kind in KINDS:
            variants = entry[kind] = {}
            for variant in VARIANTS:
                key = kind, variant
                if key in direct:
                    owners[key] = number, direct[key]
                owner, rid = owners.get(key, (None, None))
                if rid and rid not in parts:
                    parts[rid] = story_description(doc.part.related_parts[rid])
                variants[variant] = {"linkedToPrevious": number > 1 and key not in direct, "definedIn": owner,
                                     **parts.get(rid, {"paragraphs": [], "images": []})}
        entries.append(entry)
    return {"version": 1, "evenAndOddHeaders": doc.settings.odd_and_even_pages_header_footer, "sections": entries}


def apply_section_edits(doc, edits, title=""):
    if len({e.section for e in edits}) != len(edits):
        raise ValueError("Combine edits for the same section")
    if len({e.evenAndOddHeaders for e in edits if e.evenAndOddHeaders is not None}) > 1:
        raise ValueError("Odd/even page settings apply to the entire document")
    for edit in sorted(edits, key=lambda e: e.section):
        if edit.section > len(doc.sections):
            raise ValueError(f"Section {edit.section} does not exist in the output")
        section = doc.sections[edit.section - 1]
        sect = section._sectPr
        if edit.differentFirstPage is not None:
            section.different_first_page_header_footer = edit.differentFirstPage
        if edit.evenAndOddHeaders is not None:
            doc.settings.odd_and_even_pages_header_footer = edit.evenAndOddHeaders
        if edit.pageFormat is not None or edit.pageStart is not None:
            page = sect.find(qn("w:pgNumType"))
            if page is None:
                page = OxmlElement("w:pgNumType")
                sect.insert_element_before(page, "w:cols", "w:formProt", "w:vAlign", "w:noEndnote", "w:titlePg",
                                           "w:textDirection", "w:bidi", "w:rtlGutter", "w:docGrid", "w:printerSettings",
                                           "w:sectPrChange")
            if edit.pageFormat:
                page.set(qn("w:fmt"), edit.pageFormat)
            if edit.pageStart == "continue":
                page.attrib.pop(qn("w:start"), None)
            elif edit.pageStart is not None:
                page.set(qn("w:start"), str(edit.pageStart))
        for story in edit.stories:
            kind, variant = story.kind, story.variant
            if story.linkedToPrevious:
                ref = getattr(sect, f"get_{kind}Reference")(VARIANTS[variant])
                if ref is not None:
                    sect.remove(ref)
                continue
            if story.text is None and story.alignment is None and story.linkedToPrevious is None:
                continue
            refs = effective_references([s._sectPr for s in doc.sections])
            rid = refs[edit.section - 1].get((kind, variant))
            part, new_id = new_story(doc, kind, doc.part.related_parts[rid] if rid else None)
            set_reference(sect, kind, variant, new_id)
            if story.text is not None:
                _replace_story(part, story.text, title)
            if story.alignment:
                for p in part.element.iter(qn("w:p")):
                    p.get_or_add_pPr().get_or_add_jc().set(qn("w:val"), story.alignment)


def _replace_story(part, text, title):
    # Use the paragraph and character formatting of the original text, including text boxes.
    sample = next(part.element.iter(qn("w:t")), None)
    run = next(sample.iterancestors(qn("w:r")), None) if sample is not None else None
    old_p = next(sample.iterancestors(qn("w:p")), None) if sample is not None else next(part.element.iter(qn("w:p")), None)
    p = OxmlElement("w:p")
    if old_p is not None and old_p.pPr is not None:
        p.append(deepcopy(old_p.pPr))
    paragraph = Paragraph(p, None)
    for token in re.split(r"(\{(?:PAGE|NUMPAGES|SECTIONPAGES|TITLE)\})", text):
        if not token:
            continue
        is_field = token in ("{PAGE}", "{NUMPAGES}", "{SECTIONPAGES}", "{TITLE}")
        value = (title if token == "{TITLE}" else "1") if is_field else token
        new_run = paragraph.add_run(value)._r
        if run is not None and run.rPr is not None:
            new_run.insert(0, deepcopy(run.rPr))
        if is_field:
            field = OxmlElement("w:fldSimple")
            field.set(qn("w:instr"), " " + token[1:-1] + " ")
            field.set(qn("w:dirty"), "true")
            field.append(new_run)
            p.append(field)
    part.element[:] = [p]
    referenced = {value for node in p.iter() for value in node.attrib.values()}
    for rid in list(part.rels):
        if rid not in referenced:
            del part.rels[rid]


def drop_unused_stories(doc):
    used = {rid for s in doc.sections for rid in references(s._sectPr).values()}
    for rid, rel in list(doc.part.rels.items()):
        if rel.reltype in (RT.HEADER, RT.FOOTER) and rid not in used:
            del doc.part.rels[rid]
