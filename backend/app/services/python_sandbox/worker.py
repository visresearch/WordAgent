"""Spawn entry point. No GUI, model clients, project files or API configuration."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import sysconfig
import tempfile
from io import BytesIO
from pathlib import Path

from . import MAX_PNG_BYTES, MAX_QUERY
from .interpreter import Interpreter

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


def render_chart(fig) -> bytes:
    """Only encoded PNG bytes leave the worker."""
    from matplotlib import font_manager
    from matplotlib import pyplot as plt
    from matplotlib.figure import Figure
    from matplotlib.text import Text

    if not isinstance(fig, Figure):
        raise TypeError("save_chart expects a Matplotlib Figure, e.g. fig from fig, ax = plt.subplots()")
    try:
        if fig.get_figwidth() * fig.get_figheight() * 180**2 > 16_000_000:
            raise ValueError("图表尺寸过大，请减小 figsize")
        # Preserve the author's fonts and add a fallback on this figure only.
        installed = font_manager.get_font_names()
        fallback = next((name for name in _CJK_FONTS if name in installed), None)
        if fallback:
            for label in fig.findobj(Text):
                label.set_fontfamily([*label.get_fontfamily(), fallback])
        with BytesIO() as image:
            fig.savefig(image, format="png", dpi=180, bbox_inches="tight", backend="agg")
            return image.getvalue()
    finally:
        plt.close(fig)


def _prepare(directory: str):
    # Use a private font cache and single-threaded native libraries. Never load
    # a matplotlibrc, startup script or credentials from the user's home.
    os.chdir(directory)
    temp = Path(directory).resolve()
    tempfile.tempdir = str(temp)
    keep = {"SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "TZ"}
    for key in list(os.environ):
        if key.upper() not in keep:
            del os.environ[key]
    for key in ("HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR", "MPLCONFIGDIR", "XDG_CACHE_HOME"):
        os.environ[key] = str(temp)
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ["MPLBACKEND"] = "Agg"
    sys.dont_write_bytecode = True
    if sys.platform == "linux":
        import resource

        limit = 1536 * 1024**2
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY:
            limit = min(hard, limit)
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    if getattr(sys, "frozen", False):
        # PyInstaller reads lazy imports from the PYZ archive in the executable.
        runtime = [Path(sys._MEIPASS), Path(sys.executable)]
    else:
        runtime = [Path(sysconfig.get_path(key)) for key in ("stdlib", "platstdlib", "purelib", "platlib")]
        # uv run --with creates an overlay. The project's packages can live in
        # a different environment from the active interpreter's purelib.
        runtime.extend(Path(p) for p in sys.path if Path(p).name in {"site-packages", "dist-packages"})
    if sys.platform == "win32":
        runtime.append(Path(os.environ["SYSTEMROOT"]) / "Fonts")
    else:
        runtime.extend(map(Path, ("/usr/share/fonts", "/usr/local/share/fonts", "/usr/share/zoneinfo", "/etc/fonts")))
        if sys.platform == "darwin":
            runtime.extend(map(Path, ("/Library/Fonts", "/System/Library/Fonts")))
    readonly = tuple(root.resolve() for root in runtime)

    # Extra checks for incidental library operations. The interpreter's closed
    # API is what limits query capabilities, not the Python audit mechanism.
    def check(event, args):
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn")) or event in {
            "os.system",
            "os.fork",
            "os.posix_spawn",
            "os.startfile",
            "webbrowser.open",
        }:
            raise PermissionError("禁止联网或启动其他程序")
        if event == "open":
            path, _, flags = args
            if isinstance(path, int):
                return
            target = Path(os.fsdecode(path)).resolve()
            if target.is_relative_to(temp):
                return
            writing = flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
            if writing or not any(target.is_relative_to(base) for base in readonly):
                raise PermissionError("禁止访问外部文件")

    sys.addaudithook(check)


def run(channel, directory: str):
    _prepare(directory)
    charts = []

    def save_chart(fig):
        if len(charts) >= 4:
            raise ValueError("每次最多导出 4 张图")
        png = render_chart(fig)
        if sum(map(len, charts)) + len(png) > MAX_PNG_BYTES:
            raise ValueError("图表总大小超过 8 MB")
        charts.append(png)
        return f"temp/image_{hashlib.sha256(png).hexdigest()}.png"

    repl = Interpreter(save_chart)
    with channel:
        while channel.poll(300):
            try:
                data = channel.recv_bytes(MAX_QUERY)
            except EOFError:
                return
            charts.clear()
            try:
                output = repl.run(data.decode("utf-8"))
                result = {"output": output, "charts": [base64.b64encode(p).decode("ascii") for p in charts]}
            except MemoryError:
                return
            except Exception as exc:
                result = {"error": f"{type(exc).__name__}: {str(exc)[:512]}"}
            channel.send_bytes(json.dumps(result, ensure_ascii=False).encode("utf-8"))
