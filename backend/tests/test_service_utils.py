"""跨服务共用函数及工具参数的边界条件。"""

import pytest

from app.services.agent import normalize_mode
from app.services.tools.arguments import normalize_tool_args
from app.services.utils import get_env_float, get_env_int
from app.services.utils.identifiers import parse_int_like
from app.services.utils.json_repair import parse_provider_arguments
from app.services.utils.serialization import to_jsonable
from app.services.utils.settings import normalize_base_url, proxy_url_from_settings, read_user_settings


@pytest.mark.parametrize("value", ["", "0", "-1", "invalid"])
def test_environment_rejects_invalid_limits(monkeypatch, value):
    monkeypatch.setenv("LIMIT", value)
    assert get_env_int("LIMIT", 5) == 5
    assert get_env_float("LIMIT", 0.1) == 0.1


@pytest.mark.parametrize(
    "value, expected", [(" ASK ", "ask"), ("agent", "agent"), ("unknown", "agent"), (None, "agent")]
)
def test_mode_normalization(value, expected):
    assert normalize_mode(value) == expected


def test_signed_document_ids_do_not_accept_bool_or_round_floats():
    assert parse_int_like("  -42 ") == -42
    assert parse_int_like("+3") == 3
    assert parse_int_like(0) == 0
    assert parse_int_like(True) is None
    assert parse_int_like(1.2) is None


def test_tool_log_expands_embedded_json_but_mcp_preserves_plain_strings():
    value = {1: ('{"data":[1,2]}', "ordinary text")}
    assert to_jsonable(value) == {"1": ['{"data":[1,2]}', "ordinary text"]}
    assert to_jsonable(value, expand=True) == {"1": [{"data": [1, 2]}, "ordinary text"]}


def test_nested_document_arguments_repair_punctuation_once_and_keep_blank_styles():
    document = "```json\n｛“paragraphs”：［］，“styles”：｛“pS_1”：［“left”］｝，“title”：“甲，乙：丙”｝\n```"
    args = {"document": document}
    normalized = normalize_tool_args("generate_document", args)
    assert normalized["document"] == {
        "paragraphs": [],
        "styles": {"pS_1": ["left", 0, 0, 0, 0, 0, 0, "", 1]},
        "title": "甲，乙：丙",
    }
    assert args["document"] == document
    assert normalize_tool_args("edit_document", args) == args
    assert normalize_tool_args("generate_document", {"document": "bad"}) == {"document": "bad"}
    with pytest.raises(ValueError, match="JSON"):
        normalize_tool_args("read_document", "[1]")


def test_provider_repair_handles_trailing_comma_and_embedded_objects():
    assert parse_provider_arguments("{“docId”: -5,}") == {"docId": -5}
    assert parse_provider_arguments('noise {"a": 2} then {"docId": 4}') == {"docId": 4}
    assert parse_provider_arguments('{"text": "原文，保留“引号”"}') == {"text": "原文，保留“引号”"}
    assert parse_provider_arguments("not json") is None


def test_settings_read_does_not_create_or_overwrite_invalid_config(tmp_path):
    path = tmp_path / "settings.json"
    assert read_user_settings(path) == {}
    assert not path.exists()
    for contents in ("[]", "{", "null"):
        path.write_text(contents, encoding="utf-8")
        assert read_user_settings(path) == {}
        assert path.read_text(encoding="utf-8") == contents


def test_proxy_and_model_url_normalization(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"proxy":{"enabled":true,"host":" localhost ","port":8080}}', encoding="utf-8")
    settings = read_user_settings(path)
    assert proxy_url_from_settings(settings) == "http://localhost:8080"
    settings["proxy"]["enabled"] = False
    assert proxy_url_from_settings(settings) is None
    assert proxy_url_from_settings({"proxy": "invalid"}) is None
    assert normalize_base_url("https://example.com/api/") == "https://example.com/api/v1"
    assert normalize_base_url("https://example.com/api/v2/") == "https://example.com/api/v2"
    assert normalize_base_url("") == ""
