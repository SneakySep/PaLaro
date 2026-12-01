from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.auth import Plan

# These are the public tier defaults. They are seeded once by the auth
# migration; ``ensure_default_plans`` is a safe fallback for fresh databases
# and admin-bootstrap scripts.
DEFAULT_PLANS: list[dict] = [
    {
        "key": "starter",
        "name": "Starter",
        "rank": 1,
        "price_cents": 29900,
        "currency": "PHP",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": 1,
            "alternate_lines": False,
            "parlay": False,
            "parlay_max_legs": 0,
            "parlay_max_draws": 0,
            "archive": "recent",
            "export": False,
            "api_access": False,
            "alerts": False,
            "max_sessions": 1,
        },
    },
    {
        "key": "pro",
        "name": "Pro",
        "rank": 2,
        "price_cents": 79900,
        "currency": "PHP",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": None,
            "alternate_lines": True,
            "parlay": True,
            "parlay_max_legs": 6,
            "parlay_max_draws": 40_000,
            "archive": "full",
            "export": "slate",
            "api_access": False,
            "alerts": False,
            "max_sessions": 2,
        },
    },
    {
        "key": "elite",
        "name": "Elite",
        "rank": 3,
        "price_cents": 199900,
        "currency": "PHP",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": None,
            "alternate_lines": True,
            "parlay": True,
            "parlay_max_legs": 10,
            "parlay_max_draws": 100_000,
            "archive": "full",
            "export": "history",
            "api_access": False,
            "alerts": False,
            "max_sessions": 3,
        },
    },
]

DEFAULT_FEATURES: dict = {
    "game_predictions": True,
    "props": False,
    "prop_games": 0,
    "alternate_lines": False,
    "parlay": False,
    "parlay_max_legs": 0,
    "parlay_max_draws": 0,
    "archive": "recent",
    "export": False,
    "api_access": False,
    "alerts": False,
    "max_sessions": 1,
}


def ensure_default_plans(db: Session) -> list[Plan]:
    """Insert any missing default plans and return all plans by rank."""
    existing = {
        plan.key for plan in db.execute(select(Plan)).scalars().all()
    }
    changed = False
    for item in DEFAULT_PLANS:
        if item["key"] in existing:
            continue
        db.add(
            Plan(
                key=item["key"],
                name=item["name"],
                rank=item["rank"],
                price_cents=item["price_cents"],
                currency=item["currency"],
                features=dict(item["features"]),
            )
        )
        changed = True
    if changed:
        db.commit()
    return list(
        db.execute(select(Plan).order_by(Plan.rank)).scalars().all()
    )


def plan_features(plan: Plan | None) -> dict:
    features = dict(DEFAULT_FEATURES)
    if plan is not None and isinstance(plan.features, dict):
        features.update(plan.features)
    return features


def plan_dict(plan: Plan) -> dict:
    """Serialize a plan for the account and admin catalogs."""
    return {
        "id": plan.id,
        "key": plan.key,
        "name": plan.name,
        "rank": plan.rank,
        "price_cents": plan.price_cents,
        "currency": plan.currency,
        "features": plan_features(plan),
        "active": plan.active,
    }


def plan_max_sessions(plan: Plan | None) -> int:
    value = plan_features(plan).get("max_sessions", 1)
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return 1
