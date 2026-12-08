import pytest
from sqlalchemy import text

from app.core.config import settings, validate_admin_auth_settings


async def test_login_sets_opaque_session_and_protects_api(anonymous_client, db, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "correct-horse", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret", raising=False)

    anonymous = await anonymous_client.get("/api/articles/")
    assert anonymous.status_code == 401

    login = await anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
    )

    assert login.status_code == 200
    assert login.cookies.get("gzh_admin_session")
    assert "httponly" in login.headers["set-cookie"].lower()
    assert (await anonymous_client.get("/api/articles/")).status_code == 200


async def test_login_and_session_endpoint_expose_admin_session_contract(anonymous_client, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "correct-horse", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret", raising=False)

    assert (await anonymous_client.get("/api/auth/session")).status_code == 401

    login = await anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
    )
    assert login.status_code == 200
    assert login.json()["username"] == "admin"
    assert login.json()["expiresAt"]

    session = await anonymous_client.get("/api/auth/session")
    assert session.status_code == 200
    assert session.json() == {
        "username": "admin",
        "expiresAt": login.json()["expiresAt"],
    }


async def test_login_locks_after_configured_failures(anonymous_client, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "correct-horse", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret", raising=False)
    monkeypatch.setattr(settings, "ADMIN_LOGIN_MAX_FAILURES", 2, raising=False)
    monkeypatch.setattr(settings, "ADMIN_LOGIN_LOCK_SECONDS", 60, raising=False)

    for _ in range(2):
        response = await anonymous_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrong-password"},
        )
        assert response.status_code == 401

    locked = await anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
    )

    assert locked.status_code == 423
    assert locked.json()["type"] == "admin_login_locked"


async def test_logout_revokes_session_and_database_never_stores_raw_token(anonymous_client, db, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "correct-horse", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret", raising=False)

    login = await anonymous_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
    )
    raw_token = login.cookies.get("gzh_admin_session")
    assert raw_token

    token_digests = (await db.execute(text("SELECT token_digest FROM admin_sessions"))).scalars().all()
    assert token_digests
    assert raw_token not in token_digests

    logout = await anonymous_client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert (await anonymous_client.get("/api/articles/")).status_code == 401


def test_production_requires_complete_admin_auth_configuration(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", None)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", None)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", None)

    with pytest.raises(RuntimeError, match="管理员认证配置"):
        validate_admin_auth_settings()
