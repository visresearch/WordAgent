import asyncio
import re
from pathlib import Path

import pytest
from PIL import Image

from app.services.agent.tools import get_base_tools_for_mode
from app.services.python_sandbox.worker import render_chart
from app.services.tools.document_tools import _ensure_image_payload_shape
from app.services.tools.schemas import DocumentOutput


def test_agent_exports_curve_for_document(tmp_path, monkeypatch):
    monkeypatch.setenv("WENCE_DATA_DIR", str(tmp_path))
    tool = next(tool for tool in get_base_tools_for_mode("agent") if tool.name == "Python_REPL")
    assert "save_chart" in tool.description
    query = """
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

x = np.linspace(0, 2*np.pi, 100)
data = pd.DataFrame({"x": x, "y": np.sin(x)})
fig, ax = plt.subplots()
sns.lineplot(data=data, x="x", y="y", ax=ax)
print(save_chart(fig))
assert not plt.fignum_exists(fig.number)
"""
    try:
        url = asyncio.run(tool.ainvoke({"query": query})).strip()
    finally:
        tool.close()
    assert re.fullmatch(r"temp/image_[0-9a-f]{64}\.png", url), url
    path = tmp_path / "project" / url
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.convert("L").getextrema()[0] < 128
        width, height = image.size

    doc = DocumentOutput(
        paragraphs=[{"pStyle": "pS_1", "runs": [{"url": url, "width": 360}]}],
        styles={"pS_1": ["center", 18, 0, 0, 0, 0, 0, "Normal", 0]},
    ).model_dump()
    _ensure_image_payload_shape(doc)
    run = doc["paragraphs"][0]["runs"][0]
    assert Path(run["url"]) == path.resolve()
    assert run["height"] == pytest.approx(360 * height / width)


def test_save_chart_closes_only_exported_figure_on_error(monkeypatch):
    import matplotlib.pyplot as plt

    def fail_save(*args, **kwargs):
        raise OSError("Encoding failed")

    other = plt.figure()
    try:
        fig = plt.figure()
        monkeypatch.setattr(fig, "savefig", fail_save)
        with pytest.raises(OSError, match="Encoding failed"):
            render_chart(fig)
        assert not plt.fignum_exists(fig.number)
        assert plt.fignum_exists(other.number)
    finally:
        plt.close(other)
