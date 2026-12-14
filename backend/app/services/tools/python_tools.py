"""Python execution tools (agent-only)."""

from __future__ import annotations

import os
import threading
from io import BytesIO

from langchain_experimental.tools import PythonREPLTool
from langchain_experimental.utilities import PythonREPL

from app.core.config import get_wence_project_dir
from app.services.image_storage import save_image_bytes

# REPL calls run on worker threads alongside the Qt desktop. Keep plotting
# headless and defer importing the plotting libraries until a chart is needed.
os.environ.setdefault("MPLBACKEND", "Agg")

_CJK_FONTS = (
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "SimHei",
    "Heiti SC",
    "Noto Sans CJK JP",
    "Droid Sans Fallback",
)


def _save_chart(fig) -> str:
    """Export a Matplotlib figure as a project-relative PNG for generate_document."""
    from matplotlib import font_manager
    from matplotlib import pyplot as plt
    from matplotlib.figure import Figure
    from matplotlib.text import Text

    if not isinstance(fig, Figure):
        raise TypeError("save_chart expects a Matplotlib Figure, e.g. fig from fig, ax = plt.subplots()")
    try:
        # Preserve the author's fonts and add a fallback on this figure only.
        installed = font_manager.get_font_names()
        fallback = next((name for name in _CJK_FONTS if name in installed), None)
        if fallback:
            for label in fig.findobj(Text):
                label.set_fontfamily([*label.get_fontfamily(), fallback])
        with BytesIO() as image:
            fig.savefig(image, format="png", dpi=180, bbox_inches="tight", backend="agg")
            path = save_image_bytes(image.getvalue(), "image/png")
        return path.relative_to(get_wence_project_dir().resolve()).as_posix()
    finally:
        plt.close(fig)


# PythonREPL redirects process-wide stdout; only REPL calls need this lock.
# The model streams and other tools remain concurrent.
_stdout_lock = threading.Lock()


class _RequestPythonREPLTool(PythonREPLTool):
    def _run(self, query, run_manager=None):
        with _stdout_lock:
            return super()._run(query, run_manager=run_manager)


def build_python_repl(description: str):
    """Construct a Python REPL tool with project-specific description."""

    python_repl = _RequestPythonREPLTool(python_repl=PythonREPL(_globals={"save_chart": _save_chart}, _locals=None))
    if description:
        python_repl.description = description
    return python_repl


__all__ = ["build_python_repl"]
