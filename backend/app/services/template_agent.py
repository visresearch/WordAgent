"""Run the gallery writing skill with access to the selected template only."""

import asyncio
import json
from contextlib import aclosing
from threading import Lock
from uuid import UUID

from langchain.agents import create_agent
from langchain_core.tools import tool

from app.services import template_writer, templates
from app.services.agent.skills import load_skill_context
from app.services.llm_client import init_chat_model_with_reasoning, resolve_model
from app.services.middleware.document_view import DocumentViewMiddleware
from app.services.template_writer import TemplateBlock
from app.services.word_sections import SectionEdit


async def write_article(template_id: UUID, brief: str, model: str = "auto", provider: str = "") -> dict:
    if not brief.strip():
        raise ValueError("请填写写作要求。")
    entry = await asyncio.to_thread(templates.get_template, template_id)
    layout = await asyncio.to_thread(template_writer.native_layout, template_id)
    images = await asyncio.to_thread(templates.template_images, template_id)
    skill = load_skill_context("word-template-writing")
    if not skill.startswith("Skill:"):
        raise ValueError(skill)
    output = None
    output_lock = Lock()
    sections: dict[str, list[TemplateBlock]] = {}

    @tool
    def read_template_layout(start: int = 0, count: int = 40) -> list[str]:
        """Read more native DOCX block indices for composing the document. End before the next page of results."""
        if not 0 <= start < len(layout) or not 1 <= count <= 100:
            raise ValueError("Select an existing layout index and 1–100 blocks")
        return layout[start:start + count]

    @tool
    def read_template_blocks(start: int = 0, count: int = 4) -> dict:
        """Read a slice of the saved full DocxJSON with referenced styles. Use 1–40 blocks."""
        return template_writer.snapshot_range(template_id, start, count)

    @tool(response_format="content_and_artifact")
    def view_template_image(name: str) -> tuple[str, dict]:
        """Inspect one template image by its exact name from the image list."""
        templates.get_template_image(template_id, name)
        return name, {"templateId": str(template_id), "name": name}

    @tool
    def draft_template_section(name: str, blocks: list[TemplateBlock]) -> dict:
        """Stage a chapter of a long article. Reusing a name replaces that draft. Specify names in order at delivery."""
        if not name.strip() or not blocks:
            return {"error": "A section needs a name and at least one template block"}
        sections[name] = blocks
        return {"section": name, "blocks": len(blocks)}

    @tool
    def compose_template_document(title: str, blocks: list[TemplateBlock], section_names: list[str] | None = None,
                                  section_settings: list[SectionEdit] | None = None) -> dict:
        """Deliver a DOCX with optional header/footer overrides by one-based OUTPUT section.
        Each consecutive group of blocks from the same native section forms one output section.
        Include staged sections by name in order, then append blocks. Use section_settings for explicit layout requests."""
        nonlocal output
        with output_lock:
            if output is None:
                try:
                    names = section_names or []
                    if any(name not in sections for name in names):
                        return {"error": "Unknown section", "available": list(sections)}
                    staged = [block for name in names for block in sections[name]]
                    output = template_writer.compose_document(template_id, title, [*staged, *blocks], section_settings)
                except ValueError as exc:
                    return {"error": str(exc), "action": "Correct the block selection and submit again."}
            return output

    llm = init_chat_model_with_reasoning(resolve_model(model, provider), provider=provider)
    agent = create_agent(
        model=llm,
        tools=[read_template_layout, read_template_blocks, view_template_image, draft_template_section,
               compose_template_document],
        middleware=[DocumentViewMiddleware()],
        system_prompt=skill,
    )
    # Include a real sample on every run even if no additional reads are needed.
    sample = await asyncio.to_thread(template_writer.snapshot_range, template_id, 0, 3)
    context = {"template": entry["name"], "instructions": entry["instructions"], "snapshot": sample,
               "images": images, "nativeLayout": layout[:250], "nativeBlockCount": len(layout), "writingRequest": brief}
    stream = agent.astream({"messages": [{"role": "user", "content": json.dumps(context, ensure_ascii=False)}]},
                           {"recursion_limit": 32}, stream_mode="updates")
    async with aclosing(stream):
        async for _ in stream:
            if output is not None:
                return output
    raise ValueError("模型没有生成 Word 文件，请重试或补充写作要求。")
