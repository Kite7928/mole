"""HTTP-boundary helpers for the administrator session."""

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import settings


ADMIN_SESSION_COOKIE = "gzh_admin_session"


def request_requires_admin_auth(request: Request) -> bool:
    """Return whether this request must carry a valid administrator session."""
    path = request.url.path

    if request.method == "POST" and path == "/api/auth/login":
        return False
    if request.method == "GET" and (path == "/health" or path.startswith("/api/health/")):
        return False
    if path in {"/docs", "/redoc", "/openapi.json"}:
        return not settings.DEBUG

    # 演示模式：无需登录、只读、无敏感数据，公开给潜在用户试用
    if path.startswith("/api/demo/"):
        return False

    return path.startswith("/api/")


def unauthorized_response() -> JSONResponse:
    """Return the stable anonymous-access denial contract."""
    return JSONResponse(
        status_code=401,
        content={
            "detail": "请先登录管理员账号",
            "type": "admin_auth_required",
        },
    )
