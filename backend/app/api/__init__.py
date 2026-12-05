"""
WenCe AI Writing Assistant - API 模块
"""

from fastapi import APIRouter

from app.api.routes import chat, desktop, files, models, plugins, sessions, settings, skills, templates, usage

api_router = APIRouter()

api_router.include_router(usage.router, tags=["Token usage"])
api_router.include_router(desktop.router, tags=["Desktop"])

# 注册路由
api_router.include_router(chat.router, prefix="/chat", tags=["聊天处理"])
api_router.include_router(models.router, prefix="/chat", tags=["模型列表"])
api_router.include_router(files.router, prefix="/chat", tags=["文件上传"])
api_router.include_router(sessions.router, tags=["会话管理"])
api_router.include_router(settings.router, prefix="/settings", tags=["设置管理"])
api_router.include_router(skills.router, tags=["技能管理"])
api_router.include_router(plugins.router, tags=["插件"])
api_router.include_router(templates.router, tags=["文档模板"])
