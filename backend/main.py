"""
WenCe AI Writing Assistant - 入口文件
启动 FastAPI 服务和前端插件
"""

import sys
import signal
import threading
import time
import os
from pathlib import Path

if __name__ == "__main__":
    # PyInstaller launches Python workers through this executable. Divert
    # children before loading .env, Qt or the single-instance application.
    from multiprocessing import freeze_support

    freeze_support()


def configure_gui_environment() -> None:
    """在导入 Qt 前配置渲染，兼容 Linux 驱动和打包环境。"""
    # QWidget 与 Qt Quick 使用独立的渲染路径。
    os.environ.setdefault("QT_WIDGETS_RHI", "0")
    if sys.platform != "linux":
        return

    # 使用软件渲染，兼容缺少 GLX 的环境。
    os.environ.setdefault("QT_XCB_GL_INTEGRATION", "none")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")

    if getattr(sys, "frozen", False):
        # 系统 GVfs 可能依赖更新的 GLib，仅加载包内的 GIO 模块。
        bundle_dir = Path(sys._MEIPASS)
        os.environ.setdefault("GIO_MODULE_DIR", str(bundle_dir / "gio" / "modules"))
        os.environ.setdefault("GIO_EXTRA_MODULES", "")


# GUI 包初始化会导入 Qt，必须提前配置渲染。
configure_gui_environment()


def _load_runtime_env() -> list[Path]:
    """加载运行时 .env（优先可执行文件同目录），兼容 PyInstaller 与开发环境。"""
    try:
        from dotenv import load_dotenv
    except Exception:
        return []

    candidates: list[Path] = []

    # 优先：可执行文件同目录（打包后推荐放置可编辑 .env）
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).parent / ".env")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / ".env")
    else:
        # 开发环境：backend/.env
        candidates.append(Path(__file__).resolve().parent / ".env")

    # 通用兜底：当前工作目录 .env
    candidates.append(Path.cwd() / ".env")

    loaded_paths: list[Path] = []
    seen: set[Path] = set()
    for env_path in candidates:
        try:
            resolved = env_path.resolve()
        except Exception:
            resolved = env_path
        if resolved in seen:
            continue
        seen.add(resolved)

        if resolved.exists():
            load_dotenv(resolved, override=False)
            loaded_paths.append(resolved)
    return loaded_paths


def start_api_server():
    """启动 FastAPI 服务"""
    try:
        import uvicorn
        from app.core.config import settings
        from app.core.logging import get_logger
        from app.main import app

        logger = get_logger("api")
        logger.info("正在启动文策 AI 后端服务")
        logger.debug("服务配置地址：http://%s:%s", settings.HOST, settings.PORT)

        # 打包后直接使用 app 对象，而不是字符串导入
        # ws_ping_interval/timeout：默认是 (20s, 20s)，对长 LLM 思考过于激进。
        # 我们应用层每 20s 自己发 ping，这里把协议层的也放宽到 60s/180s，
        # 让"WebSocket 静默 3 分钟"成为唯一会触发断开的时间窗。
        uvicorn.run(
            app,
            host=settings.HOST,
            port=settings.PORT,
            reload=False,
            log_level=None,
            log_config=None,
            access_log=True,
            ws_ping_interval=60,
            ws_ping_timeout=180,
        )
    except Exception as e:
        from app.core.logging import get_logger

        get_logger("api").exception("API 服务启动失败: %s", e)


def _start_services(loaded_env_paths: list[Path]):
    # 尽早安装 OutputBuffer，这样 uvicorn / logging 拿到的
    # sys.stdout / sys.stderr 都是我们的 wrapper，终端界面才能显示所有输出
    from gui.views.console_interface import OutputBuffer

    OutputBuffer.install()

    from app.core.logging import configure_logging, get_logger

    configure_logging(force=True)
    logger = get_logger("main")
    if loaded_env_paths:
        for env_path in loaded_env_paths:
            logger.debug("已加载配置: %s", env_path)
    else:
        logger.debug("未找到 .env，继续使用系统环境变量")

    logger.info(r"""
██╗    ██╗███████╗███╗   ██╗ ██████╗███████╗     █████╗ ██╗
██║    ██║██╔════╝████╗  ██║██╔════╝██╔════╝    ██╔══██╗██║
██║ █╗ ██║█████╗  ██╔██╗ ██║██║     █████╗      ███████║██║
██║███╗██║██╔══╝  ██║╚██╗██║██║     ██╔══╝      ██╔══██║██║
╚███╔███╔╝███████╗██║ ╚████║╚██████╗███████╗    ██║  ██║██║
 ╚══╝╚══╝ ╚══════╝╚═╝  ╚═══╝ ╚═════╝╚══════╝    ╚═╝  ╚═╝╚═╝""")

    # 只有首次启动才可以占用 API 端口。
    threading.Thread(target=start_api_server, daemon=True).start()
    time.sleep(1)
    logger.info("正在启动桌面程序")


if __name__ == "__main__":
    loaded_env_paths = _load_runtime_env()

    from app.core.logging import get_logger
    from gui.main import start_gui

    logger = get_logger("main")

    def signal_handler(sig, frame):
        logger.info("正在安全关闭服务")
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        start_gui(start_services=lambda: _start_services(loaded_env_paths))
        # GUI 关闭后退出
        logger.info("桌面程序已关闭，正在退出")
        os._exit(0)

    except KeyboardInterrupt:
        logger.info("程序已退出")
        sys.exit(0)
    except Exception as e:
        logger.exception("程序异常退出: %s", e)
        sys.exit(1)
