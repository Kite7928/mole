"""Administrator session endpoints."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.auth import ADMIN_SESSION_COOKIE, unauthorized_response
from ..core.config import settings
from ..core.database import get_db
from ..services.admin_auth_service import (
    AdminAuthConfigurationError,
    AdminLoginLockedError,
    InvalidAdminCredentialsError,
    admin_auth_service,
)

router = APIRouter()


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)


def _apply_session_cookie(response: JSONResponse, token: str) -> None:
    response.set_cookie(
        key=ADMIN_SESSION_COOKIE,
        value=token,
        max_age=settings.ADMIN_SESSION_TTL_HOURS * 60 * 60,
        httponly=True,
        secure=settings.ADMIN_SESSION_SECURE and not settings.DEBUG,
        samesite="lax",
        path="/",
    )


@router.post("/login")
async def login(request: AdminLoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        account, token, expires_at = await admin_auth_service.login(db, request.username, request.password)
    except AdminLoginLockedError:
        return JSONResponse(
            status_code=423,
            content={"detail": "登录已临时锁定，请稍后重试", "type": "admin_login_locked"},
        )
    except InvalidAdminCredentialsError:
        return JSONResponse(
            status_code=401,
            content={"detail": "账号或密码错误", "type": "invalid_admin_credentials"},
        )
    except AdminAuthConfigurationError:
        return JSONResponse(
            status_code=503,
            content={"detail": "管理员认证尚未配置", "type": "admin_auth_not_configured"},
        )

    response = JSONResponse(
        status_code=200,
        content={"username": account.username, "expiresAt": expires_at.isoformat()},
    )
    _apply_session_cookie(response, token)
    return response


@router.get("/session")
async def get_session(request: Request, db: AsyncSession = Depends(get_db)):
    active_session = await admin_auth_service.get_active_session(
        db, request.cookies.get(ADMIN_SESSION_COOKIE)
    )
    if not active_session:
        return unauthorized_response()

    account, session = active_session
    return {"username": account.username, "expiresAt": session.expires_at.isoformat()}


@router.post("/logout")
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth_service.logout(db, request.cookies.get(ADMIN_SESSION_COOKIE))
    response = JSONResponse(status_code=200, content={"ok": True})
    response.delete_cookie(
        key=ADMIN_SESSION_COOKIE,
        httponly=True,
        secure=settings.ADMIN_SESSION_SECURE and not settings.DEBUG,
        samesite="lax",
        path="/",
    )
    return response

