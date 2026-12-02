"""Tests for the billing sandbox checker's parsing and safety guards."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx

from app.core.config import settings
from scripts import check_billing_sandbox as checker


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "request failed",
                request=httpx.Request("GET", "https://example.test"),
                response=self,
            )

    def json(self) -> dict:
        return self._payload


class FakeClient:
    def __init__(self, routes: dict[str, FakeResponse]):
        self.routes = routes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url: str, **_kwargs) -> FakeResponse:
        return self.routes[url]


def _patch_client(monkeypatch, routes: dict[str, FakeResponse]) -> None:
    factory = lambda **_kwargs: FakeClient(routes)  # noqa: E731
    monkeypatch.setattr(
        checker,
        "httpx",
        SimpleNamespace(
            Client=factory,
            HTTPError=httpx.HTTPError,
            HTTPStatusError=httpx.HTTPStatusError,
        ),
    )


def test_stripe_checker_accepts_complete_test_configuration(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_123")
    monkeypatch.setattr(settings, "public_app_url", "https://palaro.test")
    _patch_client(
        monkeypatch,
        {
            f"{checker.STRIPE_API}/v1/account": FakeResponse(
                {
                    "id": "acct_test",
                    "country": "PH",
                    "default_currency": "php",
                    "charges_enabled": True,
                }
            ),
            f"{checker.STRIPE_API}/v1/webhook_endpoints?limit=100": FakeResponse(
                {
                    "data": [
                        {
                            "url": "https://palaro.test/api/v1/billing/webhook",
                            "enabled_events": sorted(checker.STRIPE_EVENTS),
                        }
                    ]
                }
            ),
        },
    )

    assert checker.check_stripe(None) is True


def test_stripe_checker_rejects_missing_webhook_events(monkeypatch) -> None:
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_123")
    monkeypatch.setattr(settings, "public_app_url", "https://palaro.test")
    _patch_client(
        monkeypatch,
        {
            f"{checker.STRIPE_API}/v1/account": FakeResponse(
                {"id": "acct_test", "charges_enabled": True}
            ),
            f"{checker.STRIPE_API}/v1/webhook_endpoints?limit=100": FakeResponse(
                {
                    "data": [
                        {
                            "url": "https://palaro.test/api/v1/billing/webhook",
                            "enabled_events": ["checkout.session.completed"],
                        }
                    ]
                }
            ),
        },
    )

    assert checker.check_stripe(None) is False


def test_paymongo_checker_accepts_a_test_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "paymongo_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "paymongo_webhook_secret", "whsec_123")
    _patch_client(
        monkeypatch,
        {
            f"{checker.PAYMONGO_API}/v1/payments?limit=1": FakeResponse(
                {"data": [{"attributes": {"livemode": False}}]}
            )
        },
    )

    assert checker.check_paymongo(None) is True


def test_checker_refuses_live_keys(monkeypatch) -> None:
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_live_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_123")
    monkeypatch.setattr(settings, "paymongo_secret_key", "sk_live_123")
    monkeypatch.setattr(settings, "paymongo_webhook_secret", "whsec_123")

    assert checker.check_stripe(None) is False
    assert checker.check_paymongo(None) is False
