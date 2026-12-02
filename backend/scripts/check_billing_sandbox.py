"""Check billing sandbox credentials, webhooks, and a real test checkout.

Read-only by default. It verifies that the configured Stripe and PayMongo test
keys authenticate, and that the Stripe webhook endpoint is registered with the
events PaLaro handles. PayMongo does not expose a webhook-list endpoint, so the
script prints the events to compare in the dashboard.

``--create-checkout`` uses the same service path as the account page to create
a real provider checkout in test mode. Complete it with provider test
credentials, then confirm access and the admin revenue ledger. It refuses live
keys.

Examples::

    python -m scripts.check_billing_sandbox
    python -m scripts.check_billing_sandbox \\
        --create-checkout qa+ui@palaro.test --provider stripe --method card
"""

from __future__ import annotations

import argparse
import base64
import sys

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.auth import Plan, User
from app.services import billing

STRIPE_API = "https://api.stripe.com"
PAYMONGO_API = "https://api.paymongo.com"

STRIPE_EVENTS = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "checkout.session.expired",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.subscription.paused",
    "customer.subscription.resumed",
    "invoice.paid",
    "invoice.payment_succeeded",
    "invoice.payment_failed",
}

PAYMONGO_EVENTS = {
    "checkout_session.payment.paid",
    "checkout_session.payment.failed",
    "payment.paid",
    "payment.failed",
}

OK = "OK"
WARN = "WARN"
FAIL = "FAIL"


def _line(status: str, message: str) -> None:
    print(f"[{status:4}] {message}")


def _webhook_url(path: str, base: str | None = None) -> str:
    root = (base or settings.public_app_url).rstrip("/")
    return f"{root}{path}"


def check_stripe(base_url: str | None) -> bool:
    key = settings.stripe_secret_key.strip()
    if not key:
        _line(WARN, "Stripe: no secret key configured, skipping.")
        return True
    if key.startswith(("sk_live_", "rk_live_")):
        _line(FAIL, "Stripe: refusing a live key; use a test-mode key.")
        return False
    if not settings.stripe_webhook_secret.strip():
        _line(FAIL, "Stripe: STRIPE_WEBHOOK_SECRET is empty.")
        return False

    headers = {"Authorization": f"Bearer {key}"}
    try:
        with httpx.Client(timeout=20.0) as client:
            account = client.get(f"{STRIPE_API}/v1/account", headers=headers)
            webhooks = client.get(
                f"{STRIPE_API}/v1/webhook_endpoints?limit=100",
                headers=headers,
            )
        account.raise_for_status()
        webhooks.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200]
        _line(FAIL, f"Stripe: key rejected ({exc.response.status_code}): {detail}")
        return False
    except httpx.HTTPError as exc:
        _line(FAIL, f"Stripe: could not reach the API: {exc}")
        return False

    data = account.json()
    _line(
        OK,
        "Stripe: test key accepted for "
        f"{data.get('id', 'unknown account')} "
        f"({data.get('country', '??')}, "
        f"{(data.get('default_currency') or '??').upper()}).",
    )
    if not data.get("charges_enabled", False):
        _line(WARN, "Stripe: charges are not enabled on this account yet.")

    expected = _webhook_url("/api/v1/billing/webhook", base_url)
    endpoints = webhooks.json().get("data", [])
    match = next(
        (row for row in endpoints if row.get("url") == expected), None
    )
    if match is None:
        _line(FAIL, f"Stripe: no webhook endpoint registered at {expected}.")
        if endpoints:
            _line(WARN, "Stripe: registered endpoints:")
            for row in endpoints:
                print(f"        {row.get('url')}")
        return False

    enabled = set(match.get("enabled_events") or [])
    missing = sorted(STRIPE_EVENTS - enabled) if "*" not in enabled else []
    if missing:
        _line(FAIL, "Stripe: webhook is missing required events:")
        for event in missing:
            print(f"        {event}")
        return False

    _line(OK, f"Stripe: webhook {expected} has all required events.")
    return True


def check_paymongo(base_url: str | None) -> bool:
    key = settings.paymongo_secret_key.strip()
    if not key:
        _line(WARN, "PayMongo: no secret key configured, skipping.")
        return True
    if key.startswith("sk_live_"):
        _line(FAIL, "PayMongo: refusing a live key; use a test-mode key.")
        return False
    if not settings.paymongo_webhook_secret.strip():
        _line(FAIL, "PayMongo: PAYMONGO_WEBHOOK_SECRET is empty.")
        return False

    token = base64.b64encode(f"{key}:".encode()).decode()
    headers = {"Authorization": f"Basic {token}"}
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.get(
                f"{PAYMONGO_API}/v1/payments?limit=1", headers=headers
            )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200]
        _line(
            FAIL,
            f"PayMongo: key rejected ({exc.response.status_code}): {detail}",
        )
        return False
    except httpx.HTTPError as exc:
        _line(FAIL, f"PayMongo: could not reach the API: {exc}")
        return False

    rows = response.json().get("data") or []
    live = any((row.get("attributes") or {}).get("livemode") for row in rows)
    if live:
        _line(FAIL, "PayMongo: this key is serving live payments; use test mode.")
        return False

    _line(OK, "PayMongo: test key accepted.")
    expected = _webhook_url("/api/v1/billing/webhook/paymongo", base_url)
    _line(
        WARN,
        "PayMongo: confirm in the dashboard that a webhook points at "
        f"{expected} with: {', '.join(sorted(PAYMONGO_EVENTS))}.",
    )
    return True


def create_checkout(
    email: str, provider: str, plan_key: str, method: str
) -> bool:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        plan = db.scalar(select(Plan).where(Plan.key == plan_key))
        if user is None:
            _line(FAIL, f"checkout: no account exists for {email}.")
            return False
        if plan is None:
            _line(FAIL, f"checkout: no plan with key {plan_key!r}.")
            return False

        if provider == "stripe" and not billing.stripe_configured():
            _line(FAIL, "checkout: Stripe is not fully configured.")
            return False
        if provider == "paymongo" and not billing.paymongo_configured():
            _line(FAIL, "checkout: PayMongo is not fully configured.")
            return False

        try:
            result = billing.create_checkout(
                db, user, plan, method=method, interval="month"
            )
        except billing.BillingError as exc:
            _line(FAIL, f"checkout: {exc.message}")
            return False
        db.commit()

    _line(OK, f"checkout: created {provider} checkout for {email}.")
    print(f"        {result.get('checkout_url')}")
    print(
        "        Complete the payment in test mode, then check "
        "/account?tab=billing and Admin → Revenue."
    )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--webhook-base",
        help="Override PUBLIC_APP_URL when checking webhook URLs.",
    )
    parser.add_argument(
        "--create-checkout",
        metavar="EMAIL",
        help="Create a real test-mode checkout for this account.",
    )
    parser.add_argument(
        "--provider",
        choices=["stripe", "paymongo"],
        default="stripe",
    )
    parser.add_argument("--plan", default="pro")
    parser.add_argument("--method", default="card")
    args = parser.parse_args()

    if not (settings.stripe_secret_key or settings.paymongo_secret_key):
        _line(FAIL, "No billing provider keys are configured.")
        sys.exit(1)

    results = [
        check_stripe(args.webhook_base),
        check_paymongo(args.webhook_base),
    ]
    if args.create_checkout:
        results.append(
            create_checkout(
                args.create_checkout,
                args.provider,
                args.plan,
                args.method,
            )
        )

    if all(results):
        _line(OK, "Billing sandbox configuration looks ready.")
        sys.exit(0)
    _line(FAIL, "Fix the failures above before taking real payments.")
    sys.exit(1)


if __name__ == "__main__":
    main()
