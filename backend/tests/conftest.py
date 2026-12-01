"""Shared pytest fixtures."""

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.base import Base
from app.services import rate_limit
from app.services.plans import DEFAULT_PLANS

_ELITE = next(plan for plan in DEFAULT_PLANS if plan["key"] == "elite")


def make_test_user(role: str = "admin") -> SimpleNamespace:
    """A request user for tests that do not exercise the auth layer itself."""
    plan = SimpleNamespace(
        key="elite",
        name="Elite",
        rank=3,
        price_cents=199900,
        currency="PHP",
        features=dict(_ELITE["features"]),
    )
    return SimpleNamespace(
        id=1,
        email="test@palaro.local",
        name="Test User",
        role=role,
        status="active",
        plan=plan,
        access_starts_at=None,
        access_expires_at=None,
        must_change_password=False,
    )


def install_test_auth(app, role: str = "admin") -> None:
    """Bypass the session dependency for pre-auth feature tests."""
    user = make_test_user(role)
    app.dependency_overrides[get_current_user] = lambda: user


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Keep fixed-window counters from leaking between tests."""
    rate_limit.reset()
    yield
    rate_limit.reset()


@pytest.fixture(autouse=True)
def _disable_live_sync(monkeypatch):
    """Keep tests offline: TestClient enters the app lifespan."""
    monkeypatch.setattr(settings, "live_sync_enabled", False)
    # Admin 2FA is exercised explicitly; other admin tests use password-only
    # sessions so they stay focused on the action under test.
    monkeypatch.setattr(settings, "admin_require_2fa", False)


@pytest.fixture
def db_session() -> Session:
    """An isolated in-memory SQLite session with the full PaLaro schema."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
