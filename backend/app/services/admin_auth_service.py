"""Single-administrator account and opaque server-session operations."""

from datetime import datetime, timedelta
import hashlib
import hmac
import secrets

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.security import get_password_hash, verify_password
from ..models.admin_auth import AdminAccount, AdminSession


class AdminAuthConfigurationError(RuntimeError):
    """Raised when administrator credentials are not configured."""


class InvalidAdminCredentialsError(RuntimeError):
    """Raised for an unsuccessful administrator credential check."""


class AdminLoginLockedError(RuntimeError):
    """Raised when the configured lock interval is still active."""


class AdminAuthService:
    def _require_settings(self) -> None:
        required = {
            "ADMIN_USERNAME": settings.ADMIN_USERNAME,
            "ADMIN_INITIAL_PASSWORD": settings.ADMIN_INITIAL_PASSWORD,
            "ADMIN_SESSION_SECRET": settings.ADMIN_SESSION_SECRET,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise AdminAuthConfigurationError("管理员认证配置不完整")

    def _token_digest(self, token: str) -> str:
        self._require_settings()
        return hmac.new(
            settings.ADMIN_SESSION_SECRET.encode("utf-8"),
            token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    async def ensure_single_admin(self, db: AsyncSession) -> AdminAccount:
        """Create the configured account on first use and refuse configuration drift."""
        self._require_settings()
        accounts = list(
            (
                await db.execute(
                    select(AdminAccount).order_by(AdminAccount.id).limit(2)
                )
            ).scalars()
        )
        if len(accounts) > 1:
            raise AdminAuthConfigurationError("管理员账号状态异常")
        if accounts:
            account = accounts[0]
            if account.username != settings.ADMIN_USERNAME:
                raise AdminAuthConfigurationError("管理员账号与部署配置不一致")
            return account

        account = AdminAccount(
            username=settings.ADMIN_USERNAME,
            password_hash=get_password_hash(settings.ADMIN_INITIAL_PASSWORD),
        )
        db.add(account)
        await db.commit()
        await db.refresh(account)
        return account

    async def purge_expired_sessions(self, db: AsyncSession) -> None:
        await db.execute(delete(AdminSession).where(AdminSession.expires_at <= datetime.utcnow()))

    async def login(self, db: AsyncSession, username: str, password: str) -> tuple[AdminAccount, str, datetime]:
        account = await self.ensure_single_admin(db)
        now = datetime.utcnow()

        if not account.is_enabled:
            raise InvalidAdminCredentialsError()
        if account.locked_until and account.locked_until > now:
            raise AdminLoginLockedError()
        if account.locked_until and account.locked_until <= now:
            account.locked_until = None
            account.failed_login_count = 0

        if not hmac.compare_digest(username, account.username) or not verify_password(password, account.password_hash):
            account.failed_login_count += 1
            if account.failed_login_count >= settings.ADMIN_LOGIN_MAX_FAILURES:
                account.locked_until = now + timedelta(seconds=settings.ADMIN_LOGIN_LOCK_SECONDS)
            await db.commit()
            raise InvalidAdminCredentialsError()

        account.failed_login_count = 0
        account.locked_until = None
        await self.purge_expired_sessions(db)

        token = secrets.token_urlsafe(48)
        expires_at = now + timedelta(hours=settings.ADMIN_SESSION_TTL_HOURS)
        db.add(
            AdminSession(
                account_id=account.id,
                token_digest=self._token_digest(token),
                expires_at=expires_at,
            )
        )
        await db.commit()
        return account, token, expires_at

    async def get_active_session(
        self, db: AsyncSession, token: str | None
    ) -> tuple[AdminAccount, AdminSession] | None:
        if not token:
            return None

        now = datetime.utcnow()
        result = await db.execute(
            select(AdminAccount, AdminSession)
            .join(AdminSession, AdminSession.account_id == AdminAccount.id)
            .where(
                AdminSession.token_digest == self._token_digest(token),
                AdminSession.expires_at > now,
                AdminSession.revoked_at.is_(None),
                AdminAccount.is_enabled.is_(True),
            )
        )
        return result.one_or_none()

    async def authenticate_session(self, db: AsyncSession, token: str | None) -> AdminAccount | None:
        active_session = await self.get_active_session(db, token)
        return active_session[0] if active_session else None

    async def logout(self, db: AsyncSession, token: str | None) -> None:
        if not token:
            return

        result = await db.execute(
            select(AdminSession).where(AdminSession.token_digest == self._token_digest(token))
        )
        session = result.scalar_one_or_none()
        if session and session.revoked_at is None:
            session.revoked_at = datetime.utcnow()
            await db.commit()


admin_auth_service = AdminAuthService()
