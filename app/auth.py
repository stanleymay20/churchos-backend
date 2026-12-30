"""Firebase sign-in and EXOUSIA permission checks. Everything here fails closed."""
import json
import logging
import threading

import firebase_admin
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import ROLE_LEVEL, RoleEnum, User

logger = logging.getLogger(__name__)
_lock = threading.Lock()
bearer = HTTPBearer(auto_error=False)

PERMISSIONS: dict[RoleEnum, set[str]] = {RoleEnum.MEMBER: set()}
PERMISSIONS[RoleEnum.DEACON] = {"view_prophecies", "join_prayer_sessions"}
PERMISSIONS[RoleEnum.ELDER] = PERMISSIONS[RoleEnum.DEACON] | {
    "create_prophecies", "manage_prayer_sessions", "access_bible_characters",
}
PERMISSIONS[RoleEnum.APOSTLE] = PERMISSIONS[RoleEnum.ELDER] | {
    "create_scroll_compositions", "manage_users", "view_analytics",
}
PERMISSIONS[RoleEnum.NATION_SEER] = PERMISSIONS[RoleEnum.APOSTLE] | {"manage_roles"}


def _firebase_app() -> firebase_admin.App:
    settings = get_settings()
    if not settings.firebase_configured:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in is not configured on this server")
    with _lock:
        try:
            return firebase_admin.get_app()
        except ValueError:
            if settings.firebase_auth_emulator_host:
                return firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})
            source = (
                json.loads(settings.firebase_service_account_json)
                if settings.firebase_service_account_json
                else settings.firebase_service_account_path
            )
            return firebase_admin.initialize_app(credentials.Certificate(source))


def verify_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required", {"WWW-Authenticate": "Bearer"})
    app = _firebase_app()
    try:
        return firebase_auth.verify_id_token(creds.credentials, app=app, check_revoked=True)
    except Exception as exc:
        logger.info("Rejected sign-in token: %s", type(exc).__name__)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid or expired sign-in", {"WWW-Authenticate": "Bearer"}
        ) from None


def get_current_user(token: dict = Depends(verify_token), db: Session = Depends(get_db)) -> User:
    uid = token.get("uid")
    if not uid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid sign-in")
    user = db.query(User).filter(User.firebase_uid == uid).first()
    # An unverified address must never be able to claim someone else's email.
    email = token.get("email") if token.get("email_verified") else None
    if user is not None and email and user.email is None:
        user.email = email  # verified after the first sign-in
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another account holds it; carry on without an email
    if user is None:
        bootstrap = uid in get_settings().bootstrap_admin_uid_set
        user = User(
            firebase_uid=uid,
            email=email,
            name=token.get("name") or "New member",
            role=RoleEnum.NATION_SEER if bootstrap else RoleEnum.MEMBER,
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.query(User).filter(User.firebase_uid == uid).first()
            if user is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "That email already belongs to another account") from None
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")
    return user


def require(permission: str):
    def check(user: User = Depends(get_current_user)) -> User:
        if permission not in PERMISSIONS[user.role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account does not have access to this")
        return user

    return check


def outranks(actor: User, role: RoleEnum) -> bool:
    return ROLE_LEVEL[actor.role] > ROLE_LEVEL[role]
