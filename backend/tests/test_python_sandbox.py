"""Exercise the actual process boundary used by the Agent Python tool."""

import os
import threading
from pathlib import Path

import pytest

from app.services.tools import python_tools
from app.services.tools.callback import _current_stop_event


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("WENCE_DATA_DIR", str(tmp_path))
    python = python_tools.build_python_repl("test calculation")
    try:
        yield python
    finally:
        python.close()


def invoke(tool, query):
    return tool.invoke({"type": "tool_call", "name": tool.name, "id": "test", "args": {"query": query}})


def test_calculations_remain_in_worker_until_closed(tool):
    result = invoke(
        tool,
        """
from math import sqrt
import statistics as stats
data = [sqrt(x) for x in [1, 4, 9]]
print(f'{stats.mean(data):.2f}')
""",
    )
    assert result.status == "success" and result.content == "2.00\n"
    assert tool._process.pid != os.getpid()
    directory = Path(tool._directory.name)
    assert directory.is_dir()
    assert invoke(tool, "print(sum(data))").content == "6.0\n"
    assert invoke(tool, "```python\nprint(sum(data))\n```").content == "6.0\n"
    tool.close()
    assert not directory.exists()
    assert invoke(tool, "print(data)").status == "error"


def test_no_external_access_or_unrestricted_execution(tool, tmp_path):
    file = tmp_path / "input.csv"
    file.write_text("sentinel\n")
    for query in [
        "import os",
        "import socket",
        "from subprocess import run",
        "import pathlib",
        "import requests",
        "import ctypes",
        "import sys",
        "import builtins",
        "print(__builtins__)",
        "print((1).__class__)",
        "print(globals())",
        "exec('x = 3')",
        "eval('1')",
        "getattr('test', 'upper')",
        f"open({str(file)!r}, 'w')",
        f"import pandas as pd\npd.read_csv({str(file)!r})",
        f"import numpy as np\nnp.array([1]).tofile({str(file)!r})",
        "import numpy as np\nnp.load('test.npy')",
        "import pandas as pd\npd.DataFrame({'x':[1]}).eval('x')",
        "import matplotlib.pyplot as plt\nplt.savefig('output.png')",
        "while True:\n    pass",
    ]:
        result = invoke(tool, query)
        assert result.status == "error", query
        assert "sentinel" not in result.content
    assert file.read_text() == "sentinel\n"
    assert not (Path(tool._directory.name) / "output.png").exists()
    assert invoke(tool, "print(2+2)").content == "4\n"


def test_input_output_and_loop_limits(tool):
    assert invoke(tool, "a" * (python_tools.MAX_QUERY + 1)).status == "error"
    assert not tool.is_running
    for query in ["print('a' * 40000)", "10 ** 1000001", "for i in range(300000):\n    a = 1"]:
        assert invoke(tool, query).status == "error"
    assert invoke(tool, "print('ok')").content == "ok\n"


def test_timeout_stops_worker_and_allows_fresh_calculation(tool, monkeypatch):
    assert invoke(tool, "x=10").status == "success"
    with monkeypatch.context() as scoped:
        scoped.setattr(python_tools, "_TIMEOUT", 0.1)
        result = invoke(tool, "print(sum(range(10**10)))")
    assert result.status == "error" and "超时" in result.content
    assert not tool.is_running
    assert invoke(tool, "print(x)").status == "error"
    assert invoke(tool, "print(9)").content == "9\n"


def test_memory_limit_discards_worker(tool, monkeypatch):
    assert invoke(tool, "x=10").status == "success"
    monkeypatch.setattr(python_tools, "_MAX_RSS", 1)
    result = invoke(tool, "print(10)")
    assert result.status == "error" and "内存" in result.content
    assert not tool.is_running


def test_stop_during_execution_reaps_worker(tool):
    assert invoke(tool, "print(1)").status == "success"
    event = threading.Event()
    token = _current_stop_event.set(event)
    timer = threading.Timer(0.15, event.set)
    timer.start()
    try:
        result = invoke(tool, "print(sum(range(10**10)))")
        assert result.status == "error" and "停止" in result.content
        assert not tool.is_running
    finally:
        timer.cancel()
        _current_stop_event.reset(token)
