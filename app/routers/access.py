"""ScrollSeal (roles), ScrollLicense (access requests) and analytics."""
import hashlib
import secrets
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import PERMISSIONS, get_current_user, outranks, require
from ..database import get_db
from ..limits import limit
from ..models import (
    ROLE_LEVEL, AuditLog, PrayerSession, Prophecy, RequestStatus, RoleEnum, ScrollCycle,
    ScrollLicenseRequest, User, utcnow,
)

router = APIRouter(tags=["Access"])
TOKEN_LIFETIME = timedelta(days=7)


@router.get("/roles")
def roles(user: User = Depends(get_current_user)):
    return {
        "note": "Roles are software permissions only. They say nothing about anyone's standing before God.",
        "roles": [
            {"name": r.value, "level": ROLE_LEVEL[r], "permissions": sorted(PERMISSIONS[r])} for r in RoleEnum
        ],
    }


@router.get("/users")
def users(user: User = Depends(require("manage_users")), db: Session = Depends(get_db)):
    return [{"id": u.id, "name": u.name, "role": u.role.value} for u in db.query(User).order_by(User.name).limit(500)]


class RoleIn(BaseModel):
    role: RoleEnum


@router.put("/users/{user_id}/role")
def assign_role(user_id: int, body: RoleIn, actor: User = Depends(require("manage_users")), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "Not found")
    # The original checked only the new role, so an Apostle could demote a Nation Seer.
    if not outranks(actor, body.role) or not outranks(actor, target.role):
        raise HTTPException(403, "You can only change people below your own level, to a level below your own")
    db.add(AuditLog(
        actor_id=actor.id, action="role.assign", target=f"user:{target.id}",
        detail={"from": target.role.value, "to": body.role.value},
    ))
    target.role = body.role
    db.commit()
    return {"id": target.id, "name": target.name, "role": target.role.value}


class LicenseIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    role: str = Field(min_length=1, max_length=50)
    purpose: str = Field(min_length=1, max_length=5000)
    country: str = Field(min_length=2, max_length=10)
    ministry: str = Field(min_length=1, max_length=255)
    teamSize: str = Field(min_length=1, max_length=20)
    experience: str = Field(min_length=1, max_length=20)


@router.post("/scroll-license/requests", status_code=202, dependencies=[Depends(limit("license", 5, 3600))])
def request_license(body: LicenseIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    data["team_size"] = data.pop("teamSize")
    data["email"] = data["email"].lower()
    db.add(ScrollLicenseRequest(**data))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    # Same answer either way, so the form can't be used to find out who has applied.
    return {"message": "Request received. A ministry administrator will review it."}


@router.get("/scroll-license/requests")
def license_requests(user: User = Depends(require("manage_users")), db: Session = Depends(get_db)):
    rows = db.query(ScrollLicenseRequest).order_by(ScrollLicenseRequest.created_at.desc()).limit(200)
    return [
        {"id": r.id, "name": r.name, "email": r.email, "requestedRole": r.role, "ministry": r.ministry,
         "purpose": r.purpose, "status": r.status.value, "createdAt": r.created_at}
        for r in rows
    ]


@router.post("/scroll-license/requests/{request_id}/approve")
def approve_license(request_id: int, actor: User = Depends(require("manage_users")), db: Session = Depends(get_db)):
    row = db.get(ScrollLicenseRequest, request_id)
    if row is None:
        raise HTTPException(404, "Not found")
    if row.status == RequestStatus.ACTIVATED:
        raise HTTPException(409, "Already activated")
    token = secrets.token_urlsafe(32)
    row.token_hash = hashlib.sha256(token.encode()).hexdigest()
    row.token_expires_at = utcnow() + TOKEN_LIFETIME
    row.status = RequestStatus.APPROVED
    db.add(AuditLog(actor_id=actor.id, action="license.approve", target=f"license:{row.id}", detail={}))
    db.commit()
    return {"id": row.id, "activationToken": token, "expiresAt": row.token_expires_at, "emailed": False}


class ActivateIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


@router.post("/scroll-license/activate", dependencies=[Depends(limit("activate", 10, 3600))])
def activate_license(body: ActivateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The person signs in first; the token then gives that account Deacon access.
    A higher role always needs a separate, audited decision by an administrator."""
    digest = hashlib.sha256(body.token.encode()).hexdigest()
    row = (
        db.query(ScrollLicenseRequest)
        .filter(ScrollLicenseRequest.token_hash == digest, ScrollLicenseRequest.status == RequestStatus.APPROVED)
        .with_for_update().first()
    )
    expires = row.token_expires_at if row else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if row is None or expires is None or expires < utcnow() or (user.email or "").lower() != row.email:
        raise HTTPException(400, "This activation link is invalid, expired or for another email address")
    row.status, row.token_hash, row.activated_at = RequestStatus.ACTIVATED, None, utcnow()
    if user.role == RoleEnum.MEMBER:
        user.role = RoleEnum.DEACON
    db.add(AuditLog(actor_id=user.id, action="license.activate", target=f"license:{row.id}", detail={}))
    db.commit()
    return {"role": user.role.value}


@router.get("/analytics/overview")
def analytics(user: User = Depends(require("view_analytics")), db: Session = Depends(get_db)):
    """Counts of real rows only. The original returned invented verses, viewers and activity."""
    def count(model):
        return db.query(func.count(model.id)).scalar()

    return {
        "users": count(User), "prophecies": count(Prophecy),
        "scrollCycles": count(ScrollCycle), "prayerSessions": count(PrayerSession),
    }
