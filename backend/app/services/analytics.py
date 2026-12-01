"""Server-side funnel tracking.

Events are stored in the database rather than sent to a third party, so the
funnel is accurate even for users who block client trackers. Callers commit
alongside their own transaction.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.account import AnalyticsEvent


def track(
    db: Session,
    event: str,
    *,
    user_id: int | None = None,
    properties: dict | None = None,
) -> None:
    db.add(
        AnalyticsEvent(
            user_id=user_id,
            event=event[:48],
            properties=properties or {},
        )
    )
