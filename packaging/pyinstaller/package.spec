# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller build spec for WordAgent.

The spec lives under packaging/ so all paths are resolved from the repository
root instead of the current working directory. GitHub Actions can therefore run
PyInstaller from backend/ while still using this single shared spec.
"""

import os
import shutil
import subprocess
import sys
from importlib import import_module

from PyInstaller.utils.hooks import collect_submodules

# Fail before creating an unusable bundle if the asyncio native dependency is absent.
try:
    import_module("greenlet._greenlet")
except ImportError as exc:
    raise RuntimeError("SQLAlchemy asyncio requires greenlet. Run uv sync --locked before packaging.") from exc

block_cipher = None

spec_dir = os.path.abspath(SPECPATH)
repo_root = os.path.abspath(os.path.join(spec_dir, "..", ".."))
backend_dir = os.path.join(repo_root, "backend")
frontend_dir = os.path.join(repo_root, "frontend")
packaging_dir = os.path.join(repo_root, "packaging")


def _release_version():
    version = (os.environ.get("APP_VERSION") or "").strip()
    if version:
        return version

    ref_type = (os.environ.get("GITHUB_REF_TYPE") or "").strip().lower()
    ref_name = (os.environ.get("GITHUB_REF_NAME") or "").strip()
    if ref_type == "tag" and ref_name:
        return ref_name

    try:
        return subprocess.check_output(
            ["git", "describe", "--tags"],
            cwd=repo_root,
            text=True,
        ).strip()
    except Exception:
        return ""


def _data(src, dst, required=True):
    if os.path.exists(src):
        return (src, dst)
    if required:
        raise FileNotFoundError(f"Required packaging input is missing: {src}")
    return None


version_value = _release_version()
generated_env_path = ""
if version_value:
    os.environ.setdefault("APP_VERSION", version_value)
    generated_env_dir = os.path.join(spec_dir, "build", "runtime_env")
    generated_env_path = os.path.join(generated_env_dir, ".env")
    os.makedirs(generated_env_dir, exist_ok=True)
    with open(generated_env_path, "w", encoding="utf-8") as f:
        f.write(f"APP_VERSION={version_value}\n")

datas = [
    _data(os.path.join(backend_dir, "gui", "update", "install.ps1"), "gui/update"),
    _data(os.path.join(backend_dir, "gui", "update", "install-macos.sh"), "gui/update"),
    _data(os.path.join(backend_dir, "README.md"), "."),
    _data(os.path.join(backend_dir, "resources", "builtin_skills"), "resources/builtin_skills"),
    _data(os.path.join(frontend_dir, "wps_word_plugin", "dist"), "frontend"),
    _data(os.path.join(frontend_dir, "microsoft_word_plugin", "dist"), "msoffice"),
]

# Prompts, the plugin catalog, and the plugin host runner are needed at runtime.
# resources/plugins contains downloadable packages and is never collected here.
app_source = os.path.join(backend_dir, "app")
for directory, subdirs, filenames in os.walk(app_source):
    subdirs[:] = [name for name in subdirs if name != "__pycache__"]
    if os.path.relpath(directory, app_source).replace(os.sep, "/") == "services/plugins":
        subdirs[:] = []  # Only the host's Python files belong in the bundle.
    relative = os.path.relpath(directory, app_source)
    destination = os.path.join("app", relative) if relative != "." else "app"
    datas.extend((os.path.join(directory, name), destination) for name in filenames if not name.endswith(".pyc"))

optional_datas = [
    _data(os.path.join(backend_dir, "gui", "resources"), "gui/resources", required=False),
]
datas.extend(item for item in optional_datas if item)
if generated_env_path:
    datas.append((generated_env_path, "."))

uv_executable = shutil.which("uv")
if not uv_executable:
    raise FileNotFoundError("uv is required for installable Python plugins")

websearch_dir = "resources/builtin_mcp/open-websearch"
websearch_dist = os.path.join(backend_dir, websearch_dir, "dist")
node_executable = os.path.join(websearch_dist, "node.exe" if sys.platform == "win32" else "node")
if not os.path.isfile(node_executable):
    raise FileNotFoundError(f"Build backend/{websearch_dir} with npm ci --ignore-scripts and npm run build first")
for asset in ("open-websearch.mjs", "THIRD_PARTY_NOTICES.txt"):
    datas.append(_data(os.path.join(websearch_dist, asset), websearch_dir))

hiddenimports = [
    # Imported dynamically by Agent Python_REPL queries.
    "numpy",
    "pandas",
    "matplotlib.pyplot",
    "seaborn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "fastapi",
    "fastapi.responses",
    "starlette",
    "starlette.middleware",
    "starlette.middleware.cors",
    "pydantic",
    "pydantic_core",
    "pydantic_settings",
    "sqlalchemy",
    "sqlalchemy.ext.asyncio",
    "greenlet",
    "greenlet._greenlet",
    "aiosqlite",
    "openai",
    "httpx",
    "anyio",
    "langchain",
    "langchain_core",
    "langchain_openai",
    "langchain_anthropic",
    "langchain_community",
    "langgraph",
    "dotenv",
    "PySide6.QtCharts",
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtPdf",
    "PySide6.QtWidgets",
    "app",
    "app.main",
    "app.core",
    "app.core.config",
    "app.core.db",
    "app.api",
    "app.api.routes",
    "app.api.routes.chat",
    "app.api.routes.history",
    "app.api.routes.models",
    "app.api.routes.settings",
    "app.services",
    "app.services.mcp-server",
    "app.services.mcp_runtime",
    "app.services.agent",
    "app.services.chat_history",
    "app.services.llm_client",
    "app.models",
    "app.models.chat",
    "app.models.db_models",
    "app.models.doc",
    "gui",
    "gui.main",
]

hiddenimports += collect_submodules("langchain")
hiddenimports += collect_submodules("langchain_core")
hiddenimports += collect_submodules("langchain_openai")
hiddenimports += collect_submodules("langgraph")

a = Analysis(
    [os.path.join(backend_dir, "main.py")],
    pathex=[backend_dir],
    binaries=[(uv_executable, "tools"), (node_executable, websearch_dir)],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "resources.plugins",
        "wordagent_plugin_ocr",
        "wordagent_plugin_pdf",
        "pymupdf",
        "fitz",
        "pymupdf4llm",
        "pymupdf_layout",
        "rapidocr_onnxruntime",
        "onnxruntime",
        "cv2",
        "tkinter",
        "jupyter",
        "notebook",
        "tensorflow",
        "torch",
        "torchvision",
        "keras",
        "jax",
        "evaluation",
        "babel",
        "tqdm",
        "sphinx",
        "docutils",
        "openpyxl",
        "pygraphviz",
        "fsspec",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

icon_file = "robot.icns" if sys.platform == "darwin" else "robot.ico"
icon_path = os.path.join(packaging_dir, icon_file)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="wence_ai",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path if os.path.exists(icon_path) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=["node", "node.exe"],
    name="wence_ai",
)
