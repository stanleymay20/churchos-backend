"""Database models.

The original commit had both app/models.py and app/models/, on two different
SQLAlchemy bases, so the licence table could never be imported or created.
They are one package on one base now. Original table names are kept.
"""
import enum
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RoleEnum(enum.Enum):
    """EXOUSIA software permission levels. These describe what a person may do in
    the application. They are not a measure of anyone's standing before God."""

    MEMBER = "Member"
    DEACON = "Deacon"
    ELDER = "Elder"
    APOSTLE = "Apostle"
    NATION_SEER = "Nation Seer"


ROLE_LEVEL = {
    RoleEnum.MEMBER: 0,
    RoleEnum.DEACON: 1,
    RoleEnum.ELDER: 2,
    RoleEnum.APOSTLE: 3,
    RoleEnum.NATION_SEER: 4,
}


class UrgencyEnum(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class StatusEnum(enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"


class CycleStatusEnum(enum.Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    SCHEDULED = "scheduled"


class RequestStatus(enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ACTIVATED = "activated"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    role: Mapped[RoleEnum] = mapped_column(Enum(RoleEnum), default=RoleEnum.MEMBER)
    firebase_uid: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Prophecy(Base):
    """A message a named person recorded. Always attributable to its human author."""

    __tablename__ = "prophecies"
    id: Mapped[int] = mapped_column(primary_key=True)
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    urgency: Mapped[UrgencyEnum] = mapped_column(Enum(UrgencyEnum), default=UrgencyEnum.MEDIUM)
    assigned_to: Mapped[str] = mapped_column(String(255))
    status: Mapped[StatusEnum] = mapped_column(Enum(StatusEnum), default=StatusEnum.PENDING)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    scroll_cycle_id: Mapped[int | None] = mapped_column(ForeignKey("scroll_cycles.id"))
    user: Mapped[User] = relationship()


class ScrollCycle(Base):
    __tablename__ = "scroll_cycles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[CycleStatusEnum] = mapped_column(Enum(CycleStatusEnum), default=CycleStatusEnum.SCHEDULED)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PrayerSession(Base):
    __tablename__ = "prayer_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PrayerLog(Base):
    """New table: the original endpoint returned a made-up id and saved nothing."""

    __tablename__ = "prayer_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    prayer_text: Mapped[str] = mapped_column(Text)
    is_private: Mapped[bool] = mapped_column(Boolean, default=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped[User] = relationship()


class ScrollComposition(Base):
    __tablename__ = "scroll_compositions"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[dict] = mapped_column(JSON)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ScrollLicenseRequest(Base):
    __tablename__ = "scroll_license_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(50))
    purpose: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(10))
    ministry: Mapped[str] = mapped_column(String(255))
    team_size: Mapped[str] = mapped_column(String(20))
    experience: Mapped[str] = mapped_column(String(20))
    status: Mapped[RequestStatus] = mapped_column(Enum(RequestStatus), default=RequestStatus.PENDING)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(255))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



