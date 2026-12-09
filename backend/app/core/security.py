"""Password verification and compatibility dependency for the administrator session."""

from typing import Any

from fastapi import HTTPException, Request, status

# PBKDF2-SHA256 avoids the incompatible bcrypt 5.x backend in the bundled runtime.
_pwd_context = None


def _get_pwd_context():
    """延迟加载 passlib：登录时才需要，避免拖慢应用导入与启动。"""
    global _pwd_context
    if _pwd_context is None:
        from passlib.context import CryptContext

        _pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
    return _pwd_context


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return _get_pwd_context().verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return _get_pwd_context().hash(password)


async def get_current_user(request: Request) -> dict[str, Any]:
    """Expose the middleware-authenticated administrator to legacy route signatures."""
    account = getattr(request.state, "admin_account", None)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="请先登录管理员账号",
        )

    return {"user_id": str(account.id), "username": account.username}
