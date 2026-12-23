"""LangChain 对 OpenAI 兼容模型的适配，集中处理推理内容及工具调用。"""

import json
from typing import Any

from langchain_openai import ChatOpenAI as _BaseChatOpenAI

from app.core.logging import get_logger
from app.services.utils.json_repair import parse_provider_arguments, repaired_json_candidates

logger = get_logger(__name__)


def _apply_reasoning_content_patches() -> None:
    """一次性应用所有 reasoning_content 相关 patch。"""
    try:
        from langchain_openai.chat_models import base as lc_base
    except Exception:
        return

    original_format = lc_base._format_message_content

    def _patched_format_message_content(content, api="chat/completions", role=None):
        """保留 reasoning_content block，不剥离。"""
        result = original_format(content, api=api, role=role)
        if content and isinstance(content, list) and isinstance(result, list):
            for block in content:
                if isinstance(block, dict):
                    btype = block.get("type", "")
                    if btype in ("reasoning_content", "thinking") and block not in result:
                        result.append(block)
        return result

    lc_base._format_message_content = _patched_format_message_content

    # Patch _convert_from_v1_to_chat_completions：保留 reasoning block
    try:
        from langchain_openai.chat_models import _compat as lc_compat

        if hasattr(lc_compat, "_convert_from_v1_to_chat_completions"):

            def _patched_convert(message):
                if isinstance(message.content, list):
                    new_content = []
                    kept = []
                    for block in message.content:
                        if isinstance(block, dict):
                            btype = block.get("type", "")
                            if btype == "text":
                                new_content.append({"type": "text", "text": block["text"]})
                            elif btype == "tool_call":
                                pass  # 保持不变，tool_call block 正常保留
                            elif btype in ("reasoning", "reasoning_content", "thinking"):
                                # 统一转换为 reasoning_content block 类型
                                kept.append({"type": "reasoning_content", "content": block.get("content", "")})
                            else:
                                new_content.append(block)
                        else:
                            new_content.append(block)
                    # 推理内容放在最前面
                    result = message.model_copy(update={"content": kept + new_content})
                    return result
                return message

            lc_compat._convert_from_v1_to_chat_completions = _patched_convert
    except Exception as e:
        logger.error(f"[LLM] ⚠️ patch _convert_from_v1_to_chat_completions 失败: {e}")

    # Patch _convert_message_to_dict：把 additional_kwargs.reasoning_content 注入 payload
    # 同时处理 reasoning block -> top-level reasoning_content 字段的转换
    _orig_convert_dict = lc_base._convert_message_to_dict

    def _patched_convert_message_to_dict(message, api="chat/completions"):
        result = _orig_convert_dict(message, api=api)
        if isinstance(message, lc_base.AIMessage):
            # 优先从 additional_kwargs 取
            rc = message.additional_kwargs.get("reasoning_content")
            # fallback：从 content blocks 中找
            if not rc and isinstance(message.content, list):
                for block in message.content:
                    if isinstance(block, dict) and block.get("type") == "reasoning_content":
                        rc = block.get("content", "")
                        break
            if rc:
                result["reasoning_content"] = rc
                # 如果 content 是 list，确保其中有 reasoning block
                if isinstance(result.get("content"), list):
                    has_reasoning = any(
                        isinstance(b, dict) and b.get("type") == "reasoning_content" for b in result["content"]
                    )
                    if not has_reasoning:
                        result["content"] = [{"type": "reasoning_content", "content": rc}] + result["content"]
        return result

    lc_base._convert_message_to_dict = _patched_convert_message_to_dict

    # Patch _create_chat_result：确保从 API 响应中提取 reasoning_content 到 additional_kwargs
    _orig_create_chat_result = lc_base.ChatOpenAI._create_chat_result  # type: ignore

    def _patched_create_chat_result(self, response, generation_info=None):
        result = _orig_create_chat_result(self, response, generation_info)
        # 从 API 原始响应中提取 reasoning_content（DeepSeek 等模型放在 delta 中）
        response_dict = response.model_dump() if hasattr(response, "model_dump") else response
        choices = response_dict.get("choices") or []
        for choice in choices:
            delta = choice.get("delta", {})
            rc = delta.get("reasoning_content") or choice.get("message", {}).get("reasoning_content")
            if rc:
                msg = result.generations[0].message
                if hasattr(msg, "additional_kwargs"):
                    msg.additional_kwargs["reasoning_content"] = rc
                # 同时放到 content 中（LangChain 处理时会用到）
                if hasattr(msg, "content") and isinstance(msg.content, list):
                    has_reasoning = any(
                        isinstance(b, dict) and b.get("type") == "reasoning_content" for b in msg.content
                    )
                    if not has_reasoning:
                        msg.content = [{"type": "reasoning_content", "content": rc}] + msg.content
                break
        return result

    lc_base.ChatOpenAI._create_chat_result = _patched_create_chat_result  # type: ignore


def _apply_tool_call_patches() -> None:
    """完整调用与流式增量使用不同的 LangChain 解析入口。"""
    try:
        import langchain_core.output_parsers.openai_tools as openai_tools
        from langchain_core.messages.tool import tool_call

        original_parse = openai_tools.parse_tool_call

        def _patched_parse_tool_call(raw_tool_call, *, partial=False, strict=False, return_id=True):
            if "function" not in raw_tool_call:
                return None
            function = raw_tool_call["function"]
            arguments = function["arguments"]
            if partial:
                try:
                    return original_parse(raw_tool_call, partial=True, strict=strict, return_id=return_id)
                except Exception:
                    return None
            if not arguments:
                return {"name": function.get("name") or "", "args": {}, "id": raw_tool_call.get("id")}

            parsed = parse_provider_arguments(arguments)
            if parsed is None:
                return original_parse(raw_tool_call, partial=False, strict=strict, return_id=return_id)
            result = {"name": function.get("name") or "", "args": parsed}
            if return_id:
                result["id"] = raw_tool_call.get("id")
            return tool_call(**result)

        openai_tools.parse_tool_call = _patched_parse_tool_call
    except Exception as exc:
        logger.error("工具调用解析适配失败: %s", exc)

    try:
        import langchain_core.messages.ai as ai_messages
        import langchain_core.utils.json as json_utils

        original_partial = json_utils.parse_partial_json

        def _patched_parse_partial_json(s: str, *, strict: bool = False) -> Any:
            try:
                return original_partial(s, strict=strict)
            except Exception:
                for candidate in repaired_json_candidates(s, partial=True):
                    try:
                        return json.loads(candidate, strict=strict)
                    except ValueError:
                        continue
                raise

        # AIMessageChunk 也持有 parse_partial_json 的本地引用。
        json_utils.parse_partial_json = _patched_parse_partial_json
        ai_messages.parse_partial_json = _patched_parse_partial_json
    except Exception as exc:
        logger.error("流式工具调用解析适配失败: %s", exc)


_apply_reasoning_content_patches()
_apply_tool_call_patches()


class ChatOpenAI(_BaseChatOpenAI):
    """支持 reasoning_content 的 ChatOpenAI 子类。

    LangChain 底层不映射 reasoning_content 到 additional_kwargs，
    这个子类在流式处理时从原始 chunk 中提取 reasoning_content，
    注入到 AIMessageChunk.additional_kwargs["reasoning_content"] 中，
    使其可以被 agent 流式处理代码正确获取。
    """

    def _convert_chunk_to_generation_chunk(self, chunk, default_chunk_class, base_generation_info=None):
        generation_chunk = super()._convert_chunk_to_generation_chunk(chunk, default_chunk_class, base_generation_info)
        if generation_chunk is None:
            return None

        # LangChain normalizes OpenAI's prompt_tokens_details.cached_tokens,
        # but some compatible providers (notably DeepSeek) expose cache hits
        # only as top-level custom fields. Preserve the raw usage for the
        # accounting layer instead of losing those provider extensions.
        raw_usage = chunk.get("usage")
        if isinstance(raw_usage, dict):
            generation_chunk.message.response_metadata["raw_token_usage"] = dict(raw_usage)

        # 从原始 chunk 中提取 reasoning_content
        choices = chunk.get("choices", []) or chunk.get("chunk", {}).get("choices", [])
        if choices:
            delta = choices[0].get("delta", {})
            reasoning_content = delta.get("reasoning_content")
            if reasoning_content:
                msg = generation_chunk.message
                if hasattr(msg, "additional_kwargs"):
                    msg.additional_kwargs["reasoning_content"] = reasoning_content

        return generation_chunk
