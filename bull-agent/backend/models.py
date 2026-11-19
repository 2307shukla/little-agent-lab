"""
SQLAlchemy ORM Models for Bull Agent
Database models for all core entities
"""

from sqlalchemy import Column, Integer, String, Boolean, DateTime, Date, Float, Text, ForeignKey, ARRAY, JSON, DECIMAL, Enum, func, Index, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from datetime import datetime, date
import uuid
import enum

Base = declarative_base()


# ============================================
# ENUMS
# ============================================

class TaskPriority(str, enum.Enum):
    URGENT = "urgent"
    NORMAL = "normal"
    LOW = "low"


class ReminderType(str, enum.Enum):
    ONE_TIME = "one_time"
    RECURRING = "recurring"


class FinanceType(str, enum.Enum):
    INCOME = "income"
    EXPENSE = "expense"


class Theme(str, enum.Enum):
    LIGHT = "light"
    DARK = "dark"
    AUTO = "auto"


# ============================================
# MODELS
# ============================================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255))
    full_name = Column(String(255))
    avatar_url = Column(Text)
    timezone = Column(String(50), default="Asia/Kolkata")
    language = Column(String(10), default="en")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    tasks = relationship("Task", back_populates="user", cascade="all, delete-orphan")
    reminders = relationship("Reminder", back_populates="user", cascade="all, delete-orphan")
    notes = relationship("Note", back_populates="user", cascade="all, delete-orphan")
    finance_entries = relationship("FinanceEntry", back_populates="user", cascade="all, delete-orphan")
    finance_categories = relationship("FinanceCategory", back_populates="user", cascade="all, delete-orphan")
    settings = relationship("UserSettings", back_populates="user", uselist=False, cascade="all, delete-orphan")
    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_users_email", "email"),
        Index("idx_users_username", "username"),
    )


class Task(Base):
    __tablename__ = "tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(500), nullable=False)
    description = Column(Text)
    priority = Column(Enum(TaskPriority), default=TaskPriority.NORMAL)
    due_date = Column(Date)
    completed = Column(Boolean, default=False)
    completed_at = Column(DateTime(timezone=True))
    tags = Column(ARRAY(String))
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="tasks")
    reminders = relationship("Reminder", back_populates="task")

    __table_args__ = (
        Index("idx_tasks_user_id", "user_id"),
        Index("idx_tasks_completed", "completed"),
        Index("idx_tasks_due_date", "due_date"),
        Index("idx_tasks_priority", "priority"),
    )


class Reminder(Base):
    __tablename__ = "reminders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    task_id = Column(UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"))
    title = Column(String(500), nullable=False)
    reminder_type = Column(Enum(ReminderType), default=ReminderType.ONE_TIME)
    scheduled_time = Column(String(5))  # HH:MM format
    frequency = Column(String(20))  # daily, weekly, monthly, yearly
    enabled = Column(Boolean, default=True)
    last_triggered_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="reminders")
    task = relationship("Task", back_populates="reminders")

    __table_args__ = (
        Index("idx_reminders_user_id", "user_id"),
        Index("idx_reminders_enabled", "enabled"),
        Index("idx_reminders_scheduled_time", "scheduled_time"),
    )


class Note(Base):
    __tablename__ = "notes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(500), nullable=False)
    content = Column(Text, nullable=False)
    tags = Column(ARRAY(String))
    color = Column(String(20))
    is_pinned = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="notes")

    __table_args__ = (
        Index("idx_notes_user_id", "user_id"),
        Index("idx_notes_created_at", "created_at"),
        Index("idx_notes_is_pinned", "is_pinned"),
    )


class FinanceEntry(Base):
    __tablename__ = "finance_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type = Column(Enum(FinanceType), nullable=False)
    amount = Column(DECIMAL(12, 2), nullable=False)
    category = Column(String(100), nullable=False)
    description = Column(Text)
    date = Column(Date, nullable=False, default=func.current_date())
    tags = Column(ARRAY(String))
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="finance_entries")

    __table_args__ = (
        Index("idx_finance_user_id", "user_id"),
        Index("idx_finance_type", "type"),
        Index("idx_finance_category", "category"),
        Index("idx_finance_date", "date"),
    )


class FinanceCategory(Base):
    __tablename__ = "finance_categories"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    name = Column(String(100), nullable=False)
    type = Column(Enum(FinanceType), nullable=False)
    icon = Column(String(100))
    color = Column(String(20))
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=func.now())

    # Relationships
    user = relationship("User", back_populates="finance_categories")

    __table_args__ = (
        Index("idx_finance_categories_user_id", "user_id"),
    )


class SearchHistory(Base):
    __tablename__ = "search_history"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    query = Column(String(500), nullable=False)
    search_type = Column(String(50), default="general")
    results = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())

    __table_args__ = (
        Index("idx_search_history_user_id", "user_id"),
        Index("idx_search_history_created_at", "created_at"),
    )


class CodingSession(Base):
    __tablename__ = "coding_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    language = Column(String(100), nullable=False)
    task_type = Column(String(50), default="write")  # write, debug, convert, review, explain
    prompt = Column(Text, nullable=False)
    code_response = Column(Text)
    execution_time = Column(Float)
    created_at = Column(DateTime(timezone=True), default=func.now())

    __table_args__ = (
        Index("idx_coding_sessions_user_id", "user_id"),
        Index("idx_coding_sessions_language", "language"),
        Index("idx_coding_sessions_created_at", "created_at"),
    )


class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    theme = Column(Enum(Theme), default=Theme.AUTO)
    notifications_enabled = Column(Boolean, default=True)
    voice_input_enabled = Column(Boolean, default=True)
    offline_mode_enabled = Column(Boolean, default=True)
    daily_briefing_time = Column(String(5), default="09:00")  # HH:MM format
    reminder_lead_time = Column(Integer, default=30)  # minutes
    auto_save_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="settings", uselist=False)

    __table_args__ = (
        Index("idx_user_settings_user_id", "user_id"),
    )


class Session(Base):
    __tablename__ = "sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token = Column(String(255), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    ip_address = Column(String(45))  # IPv4 or IPv6
    user_agent = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=func.now())

    # Relationships
    user = relationship("User", back_populates="sessions")

    __table_args__ = (
        Index("idx_sessions_user_id", "user_id"),
        Index("idx_sessions_token", "token"),
        Index("idx_sessions_expires_at", "expires_at"),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    action = Column(String(100), nullable=False)
    entity_type = Column(String(50))
    entity_id = Column(UUID(as_uuid=True))
    changes = Column(JSONB)
    ip_address = Column(String(45))
    user_agent = Column(Text)
    created_at = Column(DateTime(timezone=True), default=func.now())

    __table_args__ = (
        Index("idx_audit_log_user_id", "user_id"),
        Index("idx_audit_log_entity", "entity_type", "entity_id"),
        Index("idx_audit_log_created_at", "created_at"),
    )
