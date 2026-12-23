"""多平台 LLM 客户端管理。"""

import re
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI

from app.core.config import get_user_settings_file
from app.core.logging import get_logger
from app.services.llm.openai_compat import ChatOpenAI
from app.services.llm.settings import (
    enrich_providers,
    load_model_parameters,
    normalize_legacy_parameters,
    provider_key,
)
from app.services.utils.settings import normalize_base_url, proxy_url_from_settings, read_user_settings

logger = get_logger(__name__)


def init_chat_model_with_reasoning(model_name: str, provider: str = ""):
    """
    创建支持 reasoning_content 的 ChatOpenAI 实例。

    等价于 langchain.chat_models.init_chat_model，但使用自定义的
    ChatOpenAI 子类，能在流式处理中正确提取 reasoning_content。
    仅用于 OpenAI 兼容接口。Anthropic 模型走 init_chat_model。
    """
    kwargs, effort = _resolve_llm_params(model_name, provider)
    model_provider = kwargs.pop("model_provider", None)

    # Anthropic 模型走标准 init_chat_model（内部会路由到 ChatAnthropic）
    if model_provider == "anthropic":
        llm = _init_chat_model_fallback(kwargs)
    else:
        # OpenAI 兼容接口：thinking 需要从顶层移到 extra_body
        if "thinking" in kwargs:
            thinking_cfg = kwargs.pop("thinking")
            extra_body = kwargs.get("extra_body") or {}
            extra_body["thinking"] = thinking_cfg
            kwargs["extra_body"] = extra_body
        llm = ChatOpenAI(**kwargs)
    # Local metadata is never sent to the provider. It controls visible reasoning
    # using exactly the configuration that created this client.
    llm._wence_reasoning_effort = effort
    return llm


def _init_chat_model_fallback(kwargs: dict):
    """Anthropic 模型走 init_chat_model，不做额外处理"""
    from langchain.chat_models import init_chat_model as _init_chat_model

    return _init_chat_model(model_provider="anthropic", **kwargs)


# ============== 配置文件路径 ==============

SETTINGS_FILE = get_user_settings_file()


# ============== 数据结构 ==============


@dataclass
class LLMProvider:
    """LLM 提供商配置"""

    name: str
    api_key: str
    base_url: str
    api_type: str  # openai (Chat Completions) / openai-responses / anthropic
    models: list[dict]  # 该 provider 下的模型列表


# ============== 配置读取 ==============


def load_user_settings() -> dict:
    """合并用户设置和 SQLite 中保存的模型参数。"""
    data = read_user_settings(SETTINGS_FILE)
    if not data:
        return {"providers": []}
    try:
        data["providers"] = enrich_providers(
            data.get("providers", []), load_model_parameters(), data.get("temperature", 0.5)
        )
        return data
    except Exception as exc:
        logger.error("加载模型参数失败: %s", exc)
        return {"providers": []}


def infer_api_type(model_id: str, base_url: str, configured_type: str = "") -> str:
    """推断 provider 的 API 类型。"""
    if configured_type in {"openai", "openai-responses", "anthropic"}:
        return configured_type

    lowered_url = (base_url or "").lower()
    lowered_model = (model_id or "").lower()

    # 官方 Anthropic 域名优先走 ChatAnthropic
    if "anthropic.com" in lowered_url:
        return "anthropic"

    # 其余场景默认走 OpenAI 兼容接口（可承载 Claude 代理/中转）
    if lowered_model.startswith("claude") and "anthropic" in lowered_url:
        return "anthropic"
    return "openai"


def get_providers_from_settings() -> dict[str, LLMProvider]:
    """从用户设置中获取所有已启用的提供商配置"""
    settings = load_user_settings()
    providers = {}

    for provider_data in settings.get("providers", []):
        if not provider_data.get("enabled", True):
            continue

        name = provider_key(provider_data.get("name", ""))
        if not name:
            continue

        base_url_raw = provider_data.get("baseUrl", "")
        configured_api_type = str(provider_data.get("apiType", "")).strip().lower()

        # 先用首个可用模型辅助推断，未提供则留空
        first_model_id = ""
        for m in provider_data.get("models", []):
            if isinstance(m, dict) and m.get("enabled", True):
                first_model_id = str(m.get("id", ""))
                break

        api_type = infer_api_type(first_model_id, base_url_raw, configured_api_type)
        normalized_base_url = base_url_raw.rstrip("/") if api_type == "anthropic" else normalize_base_url(base_url_raw)

        providers[name] = LLMProvider(
            name=provider_data.get("name", ""),
            api_key=provider_data.get("apiKey", ""),
            base_url=normalized_base_url,
            api_type=api_type,
            models=provider_data.get("models", []),
        )

    return providers


def find_provider_for_model(model_id: str, provider_name: str = "") -> tuple[LLMProvider | None, str]:
    """
    根据模型 ID 找到对应的提供商

    Returns:
        (provider, actual_model_id) - 提供商配置和实际模型ID
    """
    providers = get_providers_from_settings()

    # 遍历所有 provider，查找包含该模型的 provider
    for name, provider in providers.items():
        if provider_name and name != provider_key(provider_name):
            continue
        for model in provider.models:
            if model.get("id") == model_id and model.get("enabled", False):
                return provider, model_id

    # 如果没找到精确匹配，返回 None
    return None, model_id


def get_first_available_model() -> tuple[LLMProvider | None, str]:
    """获取第一个可用的模型"""
    providers = get_providers_from_settings()

    for provider in providers.values():
        for model in provider.models:
            if model.get("enabled", False):
                return provider, model.get("id", "")

    return None, ""


def get_custom_prompt() -> str:
    """从 user_settings.json 读取用户自定义 Prompt。"""
    return read_user_settings(SETTINGS_FILE).get("customPrompt", "") or ""


def get_proxy_url() -> str | None:
    return proxy_url_from_settings(read_user_settings(SETTINGS_FILE))


def get_reasoning_extra_body(model_name: str, effort: str = "medium") -> dict | None:
    """
    返回 OpenAI 兼容模型的 reasoning/thinking extra_body 参数。

    为未单独适配的兼容接口保留现有的多种启用参数格式。
    具体支持的字段及强度取值由提供商决定。
    """
    lowered = model_name.lower()

    # Preserve the existing compatibility fields for these providers.
    base = {
        "thinking": {"type": "enabled", "parameters": {"effort": effort}},
        "enable_thinking": True,
        "reasoning": {"type": "enabled"},
    }

    # Qwen 特定参数
    if "qwen" in lowered:
        base["thinking"] = {"type": "enabled"}

    return base


def get_disable_thinking_extra_body(model_name: str) -> dict | None:
    """
    返回禁用 thinking 的 extra_body 参数。

    为未单独适配的兼容接口保留现有的多种禁用参数格式。
    具体是否支持关闭推理由提供商决定。
    """
    # Preserve the existing compatibility fields for these providers.
    return {
        "thinking": {"type": "disabled"},
        "enable_thinking": False,
        "reasoning": {"type": "off"},
    }


def _apply_anthropic_parameters(kwargs: dict, model_name: str, effort: str, thinking_enabled: bool) -> None:
    """Map effort to Anthropic's output_config or legacy thinking-token budget."""
    lowered = model_name.lower().replace(".", "-")
    match = re.search(r"(opus|sonnet|haiku)-(\d+)(?:-(\d)(?!\d))?", lowered)
    family, major, minor = (match[1], int(match[2]), int(match[3] or 0)) if match else ("", 0, 0)
    version = (major, minor)
    adaptive = (family in {"opus", "sonnet"} and version >= (4, 6)) or major >= 5
    supports_effort = adaptive or (family == "opus" and version >= (4, 5))
    if supports_effort:
        mapped_effort = {"none": "low", "minimal": "low"}.get(effort, effort)
        if mapped_effort == "xhigh" and version < (4, 7):
            mapped_effort = "max" if adaptive else "high"
        kwargs["output_config"] = {"effort": mapped_effort}

    if adaptive:
        kwargs["thinking"] = {"type": "adaptive" if thinking_enabled else "disabled"}
    elif major >= 4 or "3-7-sonnet" in lowered:
        if thinking_enabled:
            if kwargs["max_tokens"] <= 1024:
                raise ValueError(
                    "Anthropic 深度思考要求 Max Tokens 大于 1024，请调整模型设置或将 Reasoning Effort 设为 none"
                )
            budget = {"minimal": 1024, "low": 2048, "medium": 4096, "high": 8192, "xhigh": 16384}[effort]
            kwargs["thinking"] = {"type": "enabled", "budget_tokens": min(budget, kwargs["max_tokens"] - 1)}
        else:
            kwargs["thinking"] = {"type": "disabled"}

    # Anthropic's thinking modes constrain sampling; newer models do not accept
    # sampling controls at all. See platform.claude.com/docs/en/build-with-claude/thinking.
    if (thinking_enabled and "thinking" in kwargs) or version >= (4, 7) or major >= 5:
        kwargs.pop("temperature", None)
        kwargs.pop("top_p", None)
    elif kwargs["top_p"] == 1:
        kwargs.pop("top_p")
    else:
        # Anthropic disallows setting both temperature and top_p on newer models.
        kwargs.pop("temperature")


def _resolve_llm_params(model_name: str, provider: str = "") -> tuple[dict, str]:
    """
    根据模型名解析出 init_chat_model 所需的参数及保存的推理程度。
    不处理环境变量清理/恢复（由调用方负责）。
    """
    actual_model_name = resolve_model(model_name, provider)
    provider_info, _ = find_provider_for_model(actual_model_name, provider)

    if not provider_info:
        raise ValueError(f"未找到模型 {actual_model_name} 对应的提供商配置，请在设置中添加")

    if not provider_info.api_key:
        raise ValueError(f"提供商 {provider_info.name} 未配置 API Key")

    effective_api_type = infer_api_type(actual_model_name, provider_info.base_url, provider_info.api_type)
    proxy_url = get_proxy_url()
    selected_model = next(model for model in provider_info.models if model.get("id") == actual_model_name)
    parameters = normalize_legacy_parameters(selected_model.get("parameters"))
    effort = parameters["reasoningEffort"]
    thinking_enabled = effort != "none"

    kwargs: dict = {
        "model": actual_model_name,
        "api_key": provider_info.api_key,
        "temperature": parameters["temperature"],
        "top_p": parameters["topP"],
        "max_tokens": parameters["maxTokens"],
        "streaming": True,
    }

    if effective_api_type == "anthropic":
        kwargs["model_provider"] = "anthropic"
        if provider_info.base_url:
            kwargs["base_url"] = provider_info.base_url
        if proxy_url:
            kwargs["anthropic_proxy"] = proxy_url
        _apply_anthropic_parameters(kwargs, actual_model_name, effort, thinking_enabled)
    else:
        kwargs["model_provider"] = "openai"
        kwargs["base_url"] = provider_info.base_url
        # Match the protocol selected and tested in settings. LangChain otherwise
        # automatically switches some GPT/Codex tool requests to /responses.
        kwargs["use_responses_api"] = effective_api_type == "openai-responses"
        if kwargs["use_responses_api"]:
            kwargs["store"] = False
        # OpenAI-compatible streaming APIs return usage only when explicitly
        # requested through stream_options.include_usage.
        kwargs["stream_usage"] = True
        if proxy_url:
            import httpx

            kwargs["http_client"] = httpx.Client(proxy=proxy_url)
            kwargs["http_async_client"] = httpx.AsyncClient(proxy=proxy_url)
        lowered = actual_model_name.lower()
        if "deepseek" in lowered or "deepseek.com" in provider_info.base_url.lower():
            # DeepSeek accepts medium as a compatibility alias; the switch and
            # effort belong to separate top-level request fields.
            kwargs["extra_body"] = {"thinking": {"type": "enabled" if thinking_enabled else "disabled"}}
            kwargs["reasoning_effort"] = effort if thinking_enabled else "none"
        elif re.match(r"^(?:o\d(?:-|$)|gpt-[56])", lowered):
            supports_none = re.match(r"^gpt-5\.[1-9]", lowered) is not None and "pro" not in lowered
            if effort == "none" and not supports_none:
                raise ValueError(
                    f"模型 {actual_model_name} 不支持 Reasoning Effort=none，请选择其支持的推理程度或更换模型"
                )
            kwargs["reasoning_effort"] = effort
            if kwargs["use_responses_api"]:
                kwargs["include"] = ["reasoning.encrypted_content"]
            # GPT-5.1/5.2 accept sampling only with effort=none; older reasoning
            # models do not support these fields at all.
            if not supports_none or kwargs.get("reasoning_effort") != "none":
                kwargs.pop("temperature", None)
                kwargs.pop("top_p", None)
        elif re.match(r"^gpt-[34]", lowered) or "api.openai.com" in provider_info.base_url.lower():
            pass  # Non-reasoning OpenAI models reject thinking/effort parameters.
        elif thinking_enabled:
            kwargs["reasoning_effort"] = effort
            kwargs["extra_body"] = get_reasoning_extra_body(actual_model_name, effort)
        else:
            disable_extra = get_disable_thinking_extra_body(actual_model_name)
            if disable_extra:
                kwargs["extra_body"] = disable_extra
                logger.debug("[LLM] Reasoning Effort=none，已发送禁用 thinking 参数")

    return kwargs, effort


def get_llm_init_kwargs(model_name: str, provider: str = "") -> dict:
    """
    获取 init_chat_model 所需的完整参数字典。

    用法: init_chat_model(**get_llm_init_kwargs("gpt-4o"))
    """
    kwargs, _effort = _resolve_llm_params(model_name, provider)
    return kwargs


class LLMClientManager:
    """LLM 客户端管理器"""

    _clients: dict[str, AsyncOpenAI] = {}

    @classmethod
    def get_client(cls, model_id: str) -> AsyncOpenAI:
        """
        根据模型 ID 获取对应的 AsyncOpenAI 客户端

        Args:
            model_id: 模型 ID，如 "gpt-4o", "glm-4.5"

        Returns:
            配置好的 AsyncOpenAI 客户端
        """
        # 解析模型，处理 auto
        actual_model_id = cls.resolve_model(model_id)

        # 查找对应的 provider
        provider, _ = find_provider_for_model(actual_model_id)

        if not provider:
            raise ValueError(f"未找到模型 {actual_model_id} 对应的提供商配置，请在设置中添加")

        if not provider.api_key:
            raise ValueError(f"提供商 {provider.name} 未配置 API Key")

        # 获取代理配置
        proxy_url = get_proxy_url()

        # 使用 provider name + base_url + proxy 作为缓存 key
        cache_key = f"{provider.name}:{provider.base_url}:{proxy_url or ''}"

        # 使用缓存
        if cache_key in cls._clients:
            return cls._clients[cache_key]

        # 创建新客户端
        import httpx as _httpx

        http_client = _httpx.AsyncClient(proxy=proxy_url) if proxy_url else None
        client = AsyncOpenAI(
            api_key=provider.api_key,
            base_url=provider.base_url,
            http_client=http_client,
        )

        cls._clients[cache_key] = client
        return client

    @classmethod
    def get_provider_info(cls, model_id: str) -> LLMProvider | None:
        """获取模型对应的提供商信息"""
        actual_model_id = cls.resolve_model(model_id)
        provider, _ = find_provider_for_model(actual_model_id)
        return provider

    @classmethod
    def get_default_model(cls, provider: str = "") -> str:
        """获取默认模型（第一个启用的模型，可按提供商过滤）"""
        if provider:
            # 根据提供商获取模型
            provider_config = cls._get_provider_config(provider)
            if provider_config:
                models = provider_config.get("models", [])
                for model in models:
                    if model.get("enabled", False):
                        return model.get("id", "gpt-4o")

        # 如果没找到指定提供商的模型，尝试获取第一个启用的模型
        _, model_id = get_first_available_model()
        if model_id:
            return model_id
        # 兜底返回
        return "gpt-4o"

    @classmethod
    def _get_provider_config(cls, provider_name: str) -> dict | None:
        """根据提供商名称获取配置"""
        try:
            settings_data = load_user_settings()
            for p in settings_data.get("providers", []):
                if provider_key(p.get("name", "")) == provider_key(provider_name):
                    return p
        except Exception:
            pass
        return None

    @classmethod
    def resolve_model(cls, model_id: str | None, provider: str = "") -> str:
        """
        解析模型 ID，处理 auto 和空值

        Args:
            model_id: 用户指定的模型 ID，可能是 "auto" 或具体模型
            provider: 模型提供商名称

        Returns:
            实际使用的模型 ID
        """
        if not model_id or model_id == "auto":
            return cls.get_default_model(provider)
        return model_id

    @classmethod
    def clear_cache(cls):
        """清除客户端缓存（配置变更后调用）"""
        cls._clients.clear()


# ============== 便捷函数 ==============


def get_llm_client(model_id: str) -> AsyncOpenAI:
    """获取 LLM 客户端的便捷函数"""
    return LLMClientManager.get_client(model_id)


def resolve_model(model_id: str | None, provider: str = "") -> str:
    """解析模型 ID 的便捷函数"""
    return LLMClientManager.resolve_model(model_id, provider)


def create_sync_llm_client(
    model_name: str,
    provider: str = "",
    temperature: float | None = None,
) -> Any | None:
    """
    创建同步的 ChatOpenAI 客户端（用于长期记忆提取等不需要流式的场景）。

    Args:
        model_name: 模型名称
        provider: 可选的提供商
        temperature: 可选的温度参数，不提供则使用模型默认值

    Returns:
        ChatOpenAI 实例，失败返回 None
    """
    try:
        kwargs = get_llm_init_kwargs(model_name, provider=provider)
        model_provider = kwargs.pop("model_provider", None)
        kwargs["streaming"] = False

        # Preserve provider sampling restrictions when memory extraction overrides temperature.
        if temperature is not None and "temperature" in kwargs:
            kwargs["temperature"] = temperature

        if model_provider == "anthropic":
            return _init_chat_model_fallback(kwargs)

        # OpenAI 兼容接口
        return ChatOpenAI(**kwargs)
    except Exception as e:
        logger.error(f"[LLM] 创建同步客户端失败: {e}")
        return None
