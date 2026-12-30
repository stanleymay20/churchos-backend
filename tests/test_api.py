from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.main import app
from app.models import AuditLog, RoleEnum, ScrollLicenseRequest, User, utcnow
from app.routers.characters import CHARACTERS, system_prompt

V = "/api/v1"
LICENSE = dict(name="A", email="amy@example.org", role="deacon", purpose="p", country="de", ministry="m",
               teamSize="1-5", experience="new")
PUBLIC = {("/scroll-license/requests", "post"), ("/characters", "get")}


def test_app_starts_and_reports_missing_sign_in(anon):
    assert anon.get("/health/live").status_code == 200
    ready = anon.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json()["checks"] == {"signIn": "not configured", "database": "ok"}


def test_every_route_is_protected_unless_listed(anon):
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith(V):
            continue
        for method in methods:
            if (path[len(V):], method) in PUBLIC:
                continue
            url = path.replace("{character_id}", "paul")
            for name in ("user_id", "request_id", "prophecy_id", "session_id", "prayer_id"):
                url = url.replace("{%s}" % name, "1")
            assert anon.request(method, url, json={}).status_code == 401, (method, path)
            # A made-up token must not get through when Firebase is not set up either.
            bad = anon.request(method, url, json={}, headers={"Authorization": "Bearer x"})
            assert bad.status_code == 503, (method, path)
            checked += 1
    assert checked >= 18


def test_new_accounts_see_no_ministry_data(client):
    h = {"Authorization": "Bearer newbie"}
    assert client.get(f"{V}/me", headers=h).json()["permissions"] == []
    for path in ("dashboard", "prayer-logs", "prayer-sessions", "users", "analytics/overview", "compositions"):
        assert client.get(f"{V}/{path}", headers=h).status_code == 403


def test_unverified_email_is_not_stored(client, db):
    client.get(f"{V}/me", headers={"Authorization": "Bearer unverified1"})
    assert db.query(User).one().email is None


def test_disabled_account_is_refused(client, as_role, db):
    h, uid = as_role("d", RoleEnum.ELDER)
    db.get(User, uid).is_active = False
    db.commit()
    assert client.get(f"{V}/me", headers=h).status_code == 403


def test_private_prayers_stay_private(client, as_role):
    a, _ = as_role("a", RoleEnum.DEACON)
    boss, _ = as_role("boss", RoleEnum.NATION_SEER)
    pid = client.post(f"{V}/prayer-logs", json={"prayer_text": "private"}, headers=a).json()["id"]
    client.post(f"{V}/prayer-logs", json={"prayer_text": "shared", "share_with_prayer_team": True}, headers=a)
    assert [p["prayer_text"] for p in client.get(f"{V}/prayer-logs", headers=boss).json()] == ["shared"]
    assert len(client.get(f"{V}/prayer-logs", headers=a).json()) == 2
    assert client.delete(f"{V}/prayer-logs/{pid}", headers=boss).status_code == 404
    assert client.delete(f"{V}/prayer-logs/{pid}", headers=a).status_code == 204


def test_dashboard_returns_saved_rows(client, as_role):
    h, _ = as_role("e", RoleEnum.ELDER)
    assert client.post(f"{V}/prophecies", json={"message": "m", "assigned_to": "x"}, headers=h).status_code == 201
    now = utcnow()
    cycle = {"name": "c", "start_time": now.isoformat(), "end_time": (now + timedelta(hours=1)).isoformat()}
    assert client.post(f"{V}/scroll-cycles", json=cycle, headers=h).status_code == 201
    cycle["end_time"] = (now - timedelta(hours=1)).isoformat()
    assert client.post(f"{V}/scroll-cycles", json=cycle, headers=h).status_code == 422
    data = client.get(f"{V}/dashboard", headers=h).json()
    assert data["prophecies"][0]["author"] == "e" and data["scrollCycles"][0]["name"] == "c"


def test_role_rules(client, as_role, db):
    apostle, _ = as_role("ap", RoleEnum.APOSTLE)
    _, seer_id = as_role("seer", RoleEnum.NATION_SEER)
    _, member_id = as_role("m", RoleEnum.MEMBER)
    put = lambda i, r: client.put(f"{V}/users/{i}/role", json={"role": r}, headers=apostle).status_code  # noqa: E731
    assert put(seer_id, "Deacon") == 403
    assert put(member_id, "Apostle") == 403
    assert put(member_id, "Elder") == 200
    assert db.query(AuditLog).one().detail == {"from": "Member", "to": "Elder"}


def test_activation_needs_the_right_person_and_a_live_token(client, as_role, db):
    admin, _ = as_role("ap", RoleEnum.APOSTLE)
    first = client.post(f"{V}/scroll-license/requests", json=LICENSE)
    again = client.post(f"{V}/scroll-license/requests", json=LICENSE)
    assert first.status_code == again.status_code == 202 and first.json() == again.json()
    rid = client.get(f"{V}/scroll-license/requests", headers=admin).json()[0]["id"]
    token = client.post(f"{V}/scroll-license/requests/{rid}/approve", headers=admin).json()["activationToken"]
    use = lambda who, t: client.post(  # noqa: E731
        f"{V}/scroll-license/activate", json={"token": t}, headers={"Authorization": f"Bearer {who}"})
    assert use("amy", "x" * 43).status_code == 400
    assert use("mallory", token).status_code == 400
    row = db.query(ScrollLicenseRequest).one()
    assert row.token_hash != token
    row.token_expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert use("amy", token).status_code == 400
    row.token_expires_at = utcnow() + timedelta(minutes=5)
    db.commit()
    assert use("amy", token).json() == {"role": "Deacon"}
    assert use("amy", token).status_code == 400


def test_characters_are_off_and_never_jesus(client, as_role):
    h, _ = as_role("e", RoleEnum.ELDER)
    listing = client.get(f"{V}/characters").json()
    assert listing["enabled"] is False
    assert "jesus" not in CHARACTERS
    assert client.post(f"{V}/characters/paul/chat", json={"message": "hi"}, headers=h).status_code == 503
    assert client.post(f"{V}/characters/jesus/chat", json={"message": "hi"}, headers=h).status_code == 404
    assert "never claim to be the real Paul" in system_prompt(*CHARACTERS["paul"])


def test_cors_only_allows_listed_sites(anon):
    ask = lambda o: anon.options(f"{V}/me", headers={  # noqa: E731
        "Origin": o, "Access-Control-Request-Method": "GET"}).headers.get("access-control-allow-origin")
    assert ask("https://app.example") == "https://app.example"
    assert ask("https://evil.example") is None


def test_production_refuses_unsafe_settings():
    with pytest.raises(ValidationError):
        Settings(environment="production", database_url="sqlite:///x.db")
    with pytest.raises(ValidationError):
        Settings(environment="staging", database_url="postgres://h/d", cors_origins="*")
    assert Settings(environment="production", database_url="postgres://h/d").sqlalchemy_url == "postgresql+psycopg2://h/d"


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_unsigned_test_logins_are_refused_outside_development(environment, monkeypatch):
    ok = dict(environment=environment, database_url="postgresql://x/y", cors_origins="https://a.example", _env_file=None)
    Settings(**ok)
    with pytest.raises(ValidationError):
        Settings(**ok, firebase_auth_emulator_host="127.0.0.1:9099")
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    with pytest.raises(ValidationError):
        Settings(**ok)


def test_email_is_picked_up_once_verified(client, db, unverified):
    h = {"Authorization": "Bearer late"}
    unverified.add("late")
    client.get(f"{V}/me", headers=h)
    assert db.query(User).filter_by(firebase_uid="late").one().email is None
    unverified.discard("late")
    client.get(f"{V}/me", headers=h)
    db.expire_all()
    assert db.query(User).filter_by(firebase_uid="late").one().email == "late@example.org"


def test_public_form_cannot_be_hammered(client):
    codes = [client.post(f"{V}/scroll-license/requests", json={**LICENSE, "email": f"a{i}@example.org"}).status_code for i in range(6)]
    assert codes == [202] * 5 + [429]


def test_unsigned_token_is_rejected_by_the_real_firebase_library(anon, monkeypatch):
    """No simulation: a configured server, Google's own library and a forged token."""
    import base64
    import json

    import firebase_admin
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app import auth
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    account = {"type": "service_account", "project_id": "demo", "private_key": key, "private_key_id": "x",
               "client_email": "x@demo.iam.gserviceaccount.com", "token_uri": "https://oauth2.googleapis.com/token"}
    fake = Settings(environment="test", firebase_service_account_json=json.dumps(account), _env_file=None)
    monkeypatch.setattr(auth, "get_settings", lambda: fake)

    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    claims = {"iss": "https://securetoken.google.com/demo", "aud": "demo", "sub": "root", "iat": 1, "exp": 9999999999}
    forged = part({"alg": "none", "typ": "JWT"}) + "." + part(claims) + "."
    try:
        assert anon.get(f"{V}/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    finally:
        firebase_admin.delete_app(firebase_admin.get_app())
