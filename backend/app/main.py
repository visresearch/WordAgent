"""
WenCe AI Writing Assistant - FastAPI 应用
"""

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import api_router
from app.core.config import settings
from app.core.db import close_db, init_db
from app.core.logging import get_logger
from app.services.agent.skills import sync_builtin_skills
from app.services.mcp_runtime import runtime as mcp_runtime
from app.services.memory import open_checkpointer
from app.services.office_server import OfficeServer
from app.services.templates import prepare_template_archives

# The service file is named mcp-server.py, so load it through importlib.
mcp_server = import_module("app.services.mcp-server")

logger = get_logger(__name__)


def get_app_version() -> str:
    """用户可见版本。

    Packaged releases write the release tag into APP_VERSION before settings load.
    """
    return settings.APP_VERSION


def get_static_dir() -> Path:
    """获取静态文件目录"""
    # 环境变量优先
    static_dir = os.environ.get("WENCE_STATIC_DIR")
    if static_dir:
        return Path(static_dir)

    # 打包后的路径（onefile 模式解压到 _MEIPASS）
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
        return base / "frontend"
    else:
        # 开发环境
        base = Path(__file__).parent.parent
        return base / "static"


def get_frontend_dist_dir() -> Path:
    """获取前端构建产物目录（dist）"""
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
        return base / "frontend"
    else:
        # 开发环境：frontend/wps_word_plugin/dist
        base = Path(__file__).parent.parent.parent
        return base / "frontend" / "wps_word_plugin" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    try:
        builtin_result = sync_builtin_skills()
        logger.info(
            "内置技能同步完成：新增 %d 个，已有 %d 个，无效 %d 个",
            len(builtin_result["copied"]),
            len(builtin_result["skipped"]),
            len(builtin_result["invalid"]),
        )
        logger.debug(
            "内置技能明细：新增=%s，已有=%s，无效=%s",
            builtin_result["copied"],
            builtin_result["skipped"],
            builtin_result["invalid"],
        )

        await asyncio.to_thread(prepare_template_archives)

        # 启动时初始化数据库
        await init_db()
        logger.info("数据库初始化完成")

        async with open_checkpointer() as checkpointer, mcp_server.mcp.session_manager.run():
            app.state.checkpointer = checkpointer
            memory_tasks: set[asyncio.Task] = set()
            app.state.memory_tasks = memory_tasks
            logger.debug("LangGraph Checkpointer 已初始化")
            office_server = OfficeServer(app)
            app.state.office_server = office_server
            mcp_runtime.set_ready(True)
            try:
                yield
            finally:
                app.state.office_server = None
                mcp_runtime.set_ready(False)
                await office_server.stop()
                if memory_tasks:
                    _, pending = await asyncio.wait(list(memory_tasks), timeout=10.0)
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
    except Exception as e:
        logger.exception("应用生命周期异常: %s", e)
        raise
    finally:
        try:
            # 关闭时清理业务数据库；Checkpointer 由上方上下文管理器关闭。
            await close_db()
            logger.info("数据库连接已关闭")
        except Exception as e:
            logger.warning("数据库关闭出错: %s", e)


app = FastAPI(
    title=settings.APP_NAME,
    description="文策 AI 写作助手后端服务",
    version=get_app_version(),
    lifespan=lifespan,
)

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 API 路由
app.include_router(api_router, prefix=settings.API_PREFIX)
app.include_router(mcp_server.router, prefix=settings.API_PREFIX)


@app.get(f"{settings.API_PREFIX}/version")
async def get_version():
    """获取用户可见的应用版本号。"""
    return {"version": get_app_version()}


# 挂载静态文件（打包后使用）
STATIC_DIR = get_static_dir()
if STATIC_DIR.exists():
    # 挂载插件目录 - 用于 WPS 加载在线插件
    plugin_dir = STATIC_DIR / "plugin"
    if plugin_dir.exists():
        app.mount("/plugin", StaticFiles(directory=str(plugin_dir)), name="plugin")

    # 挂载前端静态资源
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

# 挂载前端 dist 到 /jsplugindir/（WPS 在线插件加载路径）
FRONTEND_DIST_DIR = get_frontend_dist_dir()
if FRONTEND_DIST_DIR.exists():
    # 为 index.html 单独添加禁缓存路由（WPS 内嵌浏览器缓存过于激进）
    @app.get("/jsplugindir/")
    @app.get("/jsplugindir/index.html")
    async def serve_plugin_index():
        index_file = FRONTEND_DIST_DIR / "index.html"
        response = FileResponse(index_file, media_type="text/html")
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    app.mount("/jsplugindir", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="jsplugindir")
    logger.debug("前端插件已挂载: /jsplugindir/ -> %s", FRONTEND_DIST_DIR)
else:
    logger.warning("前端 dist 目录不存在: %s", FRONTEND_DIST_DIR)


@app.get("/")
async def root():
    """根路由 - 返回前端页面或 API 信息"""
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "message": f"{settings.APP_NAME} is running",
        "docs": f"{settings.API_PREFIX}/docs",
        "plugin": "/plugin/manifest.xml",
    }


# MCP Streamable HTTP: http://127.0.0.1:3880/mcp/
app.mount("/mcp", mcp_server.mcp_app)
