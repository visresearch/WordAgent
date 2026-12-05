"""
数据库 ORM 模型

会话(Session)模型：每个聊天会话是一个独立的 Session，关联到具体文档。
消息(ChatMessage)模型：每条消息属于一个 Session。
"""

from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.db import Base
from app.services.utils import generate_uuid7


class Session(Base):
    """
    聊天会话记录
    每个会话是一轮独立的对话，可关联到某个文档
    """

    __tablename__ = "sessions"

    # 内部关联键保留为整数；对外 sessionId 始终使用不可复用的 UUIDv7。
    db_id = Column("id", Integer, primary_key=True, autoincrement=True)
    id = Column("session_uuid", String(36), nullable=False, default=generate_uuid7)
    # 会话标题（默认取第一条用户消息的前50字）
    title = Column(String(255), default="新对话")
    # 最后一条消息预览
    preview = Column(Text, nullable=True)
    # 创建时间
    created_at = Column(DateTime, default=datetime.utcnow)
    # 最后更新时间
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关联的聊天消息
    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")

    __table_args__ = (Index("idx_sessions_uuid", "session_uuid", unique=True),)

    def __repr__(self):
        return f"<Session(id={self.id}, title='{self.title}')>"

    def to_dict(self):
        """转换为字典，用于 API 返回"""
        return {
            "id": self.id,
            "title": self.title,
            "preview": self.preview,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
        }


class ChatMessage(Base):
    """
    聊天消息记录
    """

    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # 关联的会话 ID
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    # 消息角色：user / assistant
    role = Column(String(20), nullable=False)
    # 消息内容（文本）
    content = Column(Text, nullable=False)
    # Agent 工具调用日志（工具名、输入、输出、错误等）
    tool_json = Column(JSON, nullable=True)
    # 选区上下文（用户选中的内容信息，可选）
    selection_context = Column(JSON, nullable=True)
    # 结构化消息内容（包含 status 和 text 类型的部分）
    content_parts = Column(JSON, nullable=True)
    # 深度思考内容（AI 推理过程，可选）
    thinking = Column(Text, nullable=True)
    # 使用的模型
    model = Column(String(64), nullable=True)
    # 使用的提供商
    provider = Column(String(64), nullable=True)
    # 使用的模式（agent/ask）
    mode = Column(String(20), nullable=True)
    # 附件文件列表（用户上传的文件，可选）
    attached_files = Column(JSON, nullable=True)
    # 创建时间
    created_at = Column(DateTime, default=datetime.utcnow)

    # 关联的会话
    session = relationship("Session", back_populates="messages")

    # 添加索引以加速按会话查询
    __table_args__ = (Index("idx_session_created", "session_id", "created_at"),)

    def __repr__(self):
        return f"<ChatMessage(id={self.id}, role='{self.role}', session_id={self.session_id})>"

    def to_dict(self):
        """转换为字典，用于 API 返回"""
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "toolJson": self.tool_json,
            "selectionContext": self.selection_context,
            "contentParts": self.content_parts,
            "thinking": self.thinking,
            "model": self.model,
            "provider": self.provider,
            "mode": self.mode,
            "attachedFiles": self.attached_files,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }


class TokenDaily(Base):
    """Hourly token buckets for the latest seven local calendar days."""

    __tablename__ = "token_daily"

    bucket_time = Column(DateTime, primary_key=True)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cached_tokens = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class TokenWeekly(Base):
    """Daily token buckets for the latest seven local calendar days."""

    __tablename__ = "token_weekly"

    usage_date = Column(Date, primary_key=True)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cached_tokens = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class ModelParameterConfig(Base):
    """Generation settings for a model within one provider."""

    __tablename__ = "model_parameters"

    provider_name = Column(String(255), primary_key=True)
    model_id = Column(String(255), primary_key=True)
    temperature = Column(Float, nullable=False, default=0.5)
    top_p = Column(Float, nullable=False, default=1)
    max_tokens = Column(Integer, nullable=False, default=8192)
    reasoning_effort = Column(String(16), nullable=False, default="medium")
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
