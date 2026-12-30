import os

os.environ.update(
    ENVIRONMENT="test", DATABASE_URL="sqlite://", BOOTSTRAP_ADMIN_UIDS="root", ENABLE_AI_CHARACTERS="false",
    FIREBASE_SERVICE_ACCOUNT_PATH="", FIREBASE_SERVICE_ACCOUNT_JSON="", FIREBASE_AUTH_EMULATOR_HOST="", CORS_ORIGINS="https://app.example",
)

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, limits, models  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def db():
    limits.reset()
    Base.metadata.create_all(engine)
    session = SessionLocal()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


@pytest.fixture
def anon(db):
    """No substitutions: real authentication code, with Firebase unconfigured."""
    return TestClient(app)


@pytest.fixture
def unverified():
    """Accounts whose email address has not been confirmed yet."""
    return set()


@pytest.fixture
def client(db, unverified):
    """Firebase itself is SIMULATED here: 'Bearer <uid>' stands for a verified token."""
    from fastapi import Depends

    def fake(creds=Depends(auth.bearer)):
        if creds is None:
            raise HTTPException(401, "Sign in required")
        uid = creds.credentials
        return {"uid": uid, "email": f"{uid}@example.org", "email_verified": not uid.startswith("unverified") and uid not in unverified, "name": uid}

    app.dependency_overrides[auth.verify_token] = fake
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def as_role(client, db):
    def make(uid, role):
        headers = {"Authorization": f"Bearer {uid}"}
        client.get("/api/v1/me", headers=headers)
        user = db.query(models.User).filter_by(firebase_uid=uid).one()
        user.role = role
        db.commit()
        return headers, user.id

    return make
