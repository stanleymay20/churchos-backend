"""Dashboard, prophecies, scroll cycles, prayer and sermon compositions."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from ..auth import PERMISSIONS, get_current_user, require
from ..database import get_db
from ..models import (
    CycleStatusEnum, PrayerLog, PrayerSession, Prophecy, ScrollComposition, ScrollCycle,
    StatusEnum, UrgencyEnum, User, utcnow,
)

router = APIRouter(tags=["Ministry"])


def _me(user: User) -> dict:
    return {
        "id": user.id, "name": user.name, "role": user.role.value,
        "permissions": sorted(PERMISSIONS[user.role]),
    }


def _prophecy(p: Prophecy) -> dict:
    return {
        "id": p.id, "message": p.message, "timestamp": p.timestamp, "urgency": p.urgency.value,
        "assignedTo": p.assigned_to, "status": p.status.value,
        "author": p.user.name, "role": p.user.role.value,
    }


def _cycle(c: ScrollCycle) -> dict:
    return {"id": c.id, "name": c.name, "startTime": c.start_time, "endTime": c.end_time, "status": c.status.value}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return _me(user)


@router.get("/dashboard")
def dashboard(user: User = Depends(require("view_prophecies")), db: Session = Depends(get_db)):
    prophecies = (
        db.query(Prophecy).options(joinedload(Prophecy.user)).order_by(Prophecy.timestamp.desc()).limit(50).all()
    )
    cycles = db.query(ScrollCycle).order_by(ScrollCycle.start_time.desc()).limit(20).all()
    return {
        "currentUser": _me(user),
        "prophecies": [_prophecy(p) for p in prophecies],
        "scrollCycles": [_cycle(c) for c in cycles],
    }


class ProphecyIn(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    assigned_to: str = Field(min_length=1, max_length=255)
    urgency: UrgencyEnum = UrgencyEnum.MEDIUM


@router.post("/prophecies", status_code=201)
def create_prophecy(body: ProphecyIn, user: User = Depends(require("create_prophecies")), db: Session = Depends(get_db)):
    row = Prophecy(**body.model_dump(), user_id=user.id)
    db.add(row)
    db.commit()
    return _prophecy(row)


class ProphecyStatusIn(BaseModel):
    status: StatusEnum


@router.patch("/prophecies/{prophecy_id}")
def update_prophecy(
    prophecy_id: int, body: ProphecyStatusIn,
    user: User = Depends(require("create_prophecies")), db: Session = Depends(get_db),
):
    row = db.get(Prophecy, prophecy_id)
    if row is None:
        raise HTTPException(404, "Not found")
    row.status = body.status
    db.commit()
    return _prophecy(row)


class CycleIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    start_time: datetime
    end_time: datetime
    status: CycleStatusEnum = CycleStatusEnum.SCHEDULED

    @model_validator(mode="after")
    def _ordered(self):
        if (self.start_time.tzinfo is None) != (self.end_time.tzinfo is None):
            raise ValueError("start_time and end_time must use the same time zone style")
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


@router.post("/scroll-cycles", status_code=201)
def create_cycle(body: CycleIn, user: User = Depends(require("manage_prayer_sessions")), db: Session = Depends(get_db)):
    row = ScrollCycle(**body.model_dump(), creator_id=user.id)
    db.add(row)
    db.commit()
    return _cycle(row)


class SessionIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    start_time: datetime = Field(default_factory=utcnow)


def _session(s: PrayerSession) -> dict:
    return {"id": s.id, "title": s.title, "description": s.description, "startTime": s.start_time, "endTime": s.end_time}


@router.get("/prayer-sessions")
def list_sessions(user: User = Depends(require("join_prayer_sessions")), db: Session = Depends(get_db)):
    rows = db.query(PrayerSession).filter(PrayerSession.end_time.is_(None))
    return [_session(s) for s in rows.order_by(PrayerSession.start_time.desc()).limit(50)]


@router.post("/prayer-sessions", status_code=201)
def create_session(
    body: SessionIn, user: User = Depends(require("manage_prayer_sessions")), db: Session = Depends(get_db)
):
    row = PrayerSession(**body.model_dump(), creator_id=user.id)
    db.add(row)
    db.commit()
    return _session(row)


@router.post("/prayer-sessions/{session_id}/end")
def end_session(session_id: int, user: User = Depends(require("manage_prayer_sessions")), db: Session = Depends(get_db)):
    row = db.get(PrayerSession, session_id)
    if row is None:
        raise HTTPException(404, "Not found")
    row.end_time = row.end_time or utcnow()
    db.commit()
    return _session(row)


class PrayerIn(BaseModel):
    prayer_text: str = Field(min_length=1, max_length=5000)
    share_with_prayer_team: bool = False


def _prayer(p: PrayerLog) -> dict:
    return {
        "id": p.id, "user_name": p.user.name, "prayer_text": p.prayer_text,
        "timestamp": p.created_at, "private": p.is_private,
    }


@router.get("/prayer-logs")
def list_prayers(
    limit: int = Query(50, ge=1, le=100),
    user: User = Depends(require("join_prayer_sessions")), db: Session = Depends(get_db),
):
    rows = (
        db.query(PrayerLog).options(joinedload(PrayerLog.user))
        .filter(or_(PrayerLog.user_id == user.id, PrayerLog.is_private.is_(False)))
        .order_by(PrayerLog.created_at.desc()).limit(limit)
    )
    return [_prayer(p) for p in rows]


@router.post("/prayer-logs", status_code=201)
def create_prayer(body: PrayerIn, user: User = Depends(require("join_prayer_sessions")), db: Session = Depends(get_db)):
    row = PrayerLog(prayer_text=body.prayer_text, is_private=not body.share_with_prayer_team, user_id=user.id)
    db.add(row)
    db.commit()
    return _prayer(row)


@router.delete("/prayer-logs/{prayer_id}", status_code=204)
def delete_prayer(prayer_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.get(PrayerLog, prayer_id)
    # Someone else's prayer looks the same as a missing one.
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found")
    db.delete(row)
    db.commit()


class CompositionIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    body: str = Field(max_length=20000)
    type: str = Field(pattern="^(scripture|worship|image)$")


def _composition(c: ScrollComposition) -> dict:
    return {"id": c.id, "title": c.title, "updatedAt": c.updated_at, **c.content}


@router.get("/compositions")
def list_compositions(user: User = Depends(require("create_scroll_compositions")), db: Session = Depends(get_db)):
    rows = db.query(ScrollComposition).filter(ScrollComposition.creator_id == user.id)
    return [_composition(c) for c in rows.order_by(ScrollComposition.updated_at.desc()).limit(100)]


@router.post("/compositions", status_code=201)
def create_composition(
    body: CompositionIn, user: User = Depends(require("create_scroll_compositions")), db: Session = Depends(get_db)
):
    row = ScrollComposition(title=body.title, content={"body": body.body, "type": body.type}, creator_id=user.id)
    db.add(row)
    db.commit()
    return _composition(row)
