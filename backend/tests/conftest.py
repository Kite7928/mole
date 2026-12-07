import pytest
from contextlib import asynccontextmanager
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.core.database import get_db, Base
from app.core.config import settings


# Test database URL
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


# Create test engine
test_engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

# Create test session maker
TestSessionLocal = async_sessionmaker(
    test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@pytest.fixture(scope="function")
async def db_session():
    """Create a test database session."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with TestSessionLocal() as session:
        yield session

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture(scope="function")
async def db(db_session: AsyncSession):
    """兼容旧测试命名：db -> db_session"""
    yield db_session


@pytest.fixture(scope="function")
async def anonymous_client(db_session: AsyncSession):
    """Create a client with the test database but no authenticated session."""
    async def override_get_db():
        yield db_session

    @asynccontextmanager
    async def override_admin_auth_session_context():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.state.admin_auth_session_context = override_admin_auth_session_context

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
    from app.core.database import get_db_session
    app.state.admin_auth_session_context = get_db_session


@pytest.fixture(scope="function")
async def client(anonymous_client: AsyncClient, monkeypatch):
    """Create an authenticated client so existing API tests keep exercising routes."""
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "test-admin", raising=False)
    monkeypatch.setattr(settings, "ADMIN_INITIAL_PASSWORD", "test-password", raising=False)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret", raising=False)
    login = await anonymous_client.post(
        "/api/auth/login",
        json={"username": "test-admin", "password": "test-password"},
    )
    assert login.status_code == 200
    yield anonymous_client
