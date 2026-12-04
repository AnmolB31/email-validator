"""Email activity / engagement scoring.

Production path
---------------
1. Send mail through an ESP (SendGrid, SES, Mailgun, …).
2. ESP posts open/click/reply/bounce webhooks → `/api/v1/webhooks/engagement`.
3. Events land in `engagement_events` (keyed by blind index, no raw email required later).
4. Activity API aggregates those events into a score (+ optional mailbox heuristic).

POC modes (`ACTIVITY_PROVIDER`)
-------------------------------
- heuristic  — mailbox-quality estimate only (default, no ESP needed)
- demo_esp   — simulated opens/clicks (stable per email) for presentations
- blended    — demo/real ESP telemetry + mailbox heuristic combined
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EngagementEvent
from app.services.deliverability import estimate_activity_from_validation
from app.services.privacy import blind_index, encrypt_text


def _band(score: int) -> str:
    return "high" if score >= 75 else "medium" if score >= 45 else "low"


def _recommendation(band: str, *, has_telemetry: bool) -> str:
    if has_telemetry:
        if band == "high":
            return "Strong recent engagement — prioritize for follow-ups."
        if band == "medium":
            return "Some engagement history — worth nurturing."
        return "Little/no recent engagement — suppress or re-permission."
    return (
        "Prioritize for outreach — strong engagement likelihood."
        if band == "high"
        else (
            "Use with caution — moderate engagement likelihood."
            if band == "medium"
            else "Deprioritize — low engagement likelihood from mailbox signals."
        )
    )


def _demo_telemetry(email: str) -> dict[str, Any]:
    """Deterministic fake ESP metrics so demos look like live telemetry."""
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
    opens = int(digest[0:2], 16) % 12  # 0–11
    clicks = min(opens, int(digest[2:4], 16) % 5)  # 0–4, ≤ opens
    replies = 1 if int(digest[4:6], 16) % 7 == 0 and opens > 0 else 0
    days_ago = int(digest[6:8], 16) % 45  # last activity within ~45d if any
    last_at = None
    if opens or clicks or replies:
        last_at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()

    # Score from engagement intensity
    score = min(100, 20 + opens * 6 + clicks * 10 + replies * 15)
    if opens == 0 and clicks == 0:
        score = min(score, 28)

    signals = []
    if opens:
        signals.append(f"ESP opens (demo): {opens}")
    if clicks:
        signals.append(f"ESP clicks (demo): {clicks}")
    if replies:
        signals.append(f"ESP replies (demo): {replies}")
    if last_at:
        signals.append(f"Last engagement (demo): {last_at[:10]}")
    if not signals:
        signals.append("ESP demo: no opens/clicks in simulated window")

    return {
        "opens": opens,
        "clicks": clicks,
        "replies": replies,
        "last_engagement_at": last_at,
        "score": score,
        "signals": signals,
        "source": "demo_esp",
    }


def _aggregate_stored_events(db: Session, email: str) -> dict[str, Any] | None:
    idx = blind_index(email.strip().lower())
    if not idx:
        return None
    rows = (
        db.query(EngagementEvent)
        .filter(EngagementEvent.email_blind_index == idx)
        .order_by(EngagementEvent.occurred_at.desc())
        .limit(500)
        .all()
    )
    if not rows:
        return None

    opens = sum(1 for r in rows if r.event_type == "open")
    clicks = sum(1 for r in rows if r.event_type == "click")
    replies = sum(1 for r in rows if r.event_type == "reply")
    last_at = rows[0].occurred_at.astimezone(timezone.utc).isoformat() if rows else None

    score = min(100, 20 + opens * 6 + clicks * 10 + replies * 15)
    if opens == 0 and clicks == 0 and replies == 0:
        score = min(score, 25)

    signals = [
        f"Stored ESP opens: {opens}",
        f"Stored ESP clicks: {clicks}",
        f"Stored ESP replies: {replies}",
    ]
    if last_at:
        signals.append(f"Last engagement: {last_at[:10]}")

    sources = sorted({r.source for r in rows if r.source})
    return {
        "opens": opens,
        "clicks": clicks,
        "replies": replies,
        "last_engagement_at": last_at,
        "score": score,
        "signals": signals,
        "source": ",".join(sources) if sources else "webhook",
    }


def record_engagement_event(
    db: Session,
    *,
    email: str,
    event_type: str,
    source: str = "webhook",
    occurred_at: datetime | None = None,
    meta: dict[str, Any] | None = None,
) -> EngagementEvent:
    event_type = event_type.lower().strip()
    if event_type not in {"open", "click", "reply", "bounce", "delivered", "unsubscribe"}:
        raise ValueError(f"Unsupported event_type: {event_type}")

    normalized = email.strip().lower()
    idx = blind_index(normalized)
    if not idx:
        raise ValueError("Email required for engagement event")
    row = EngagementEvent(
        email_blind_index=idx,
        email_ciphertext=encrypt_text(normalized),
        event_type=event_type,
        source=source[:64],
        occurred_at=occurred_at or datetime.now(timezone.utc),
        meta_json=json.dumps(meta or {}, separators=(",", ":")),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def resolve_activity(db: Session, email: str) -> dict[str, Any]:
    settings = get_settings()
    provider = (settings.activity_provider or "heuristic").lower().strip()
    heuristic = estimate_activity_from_validation(email)

    stored = _aggregate_stored_events(db, email)
    demo = _demo_telemetry(email) if provider in {"demo_esp", "blended"} else None

    telemetry = stored or (demo if provider in {"demo_esp", "blended"} else None)

    if provider == "heuristic" or telemetry is None:
        return {
            **heuristic,
            "telemetry": None,
            "provider": "heuristic",
            "method": "mailbox_quality_heuristic",
            "disclaimer": (
                "Engagement likelihood from mailbox-quality signals. "
                "Set ACTIVITY_PROVIDER=demo_esp or blended for simulated ESP telemetry, "
                "or POST real events to /api/v1/webhooks/engagement."
            ),
        }

    if provider == "demo_esp" and stored is None:
        score = int(telemetry["score"])
        band = _band(score)
        return {
            "ok": True,
            "email": heuristic["email"],
            "activity_score": score,
            "band": band,
            "signals": list(telemetry["signals"]),
            "recommendation": _recommendation(band, has_telemetry=True),
            "method": "demo_esp_telemetry",
            "provider": "demo_esp",
            "validation_status": heuristic["validation_status"],
            "validation_score": heuristic["validation_score"],
            "telemetry": {
                "opens": telemetry["opens"],
                "clicks": telemetry["clicks"],
                "replies": telemetry["replies"],
                "last_engagement_at": telemetry["last_engagement_at"],
                "source": telemetry["source"],
            },
            "disclaimer": (
                "Demo ESP telemetry (deterministic simulation for presentations). "
                "Replace with live ESP webhooks for production opens/clicks/replies."
            ),
        }

    # blended or real stored events
    h_score = int(heuristic["activity_score"])
    t_score = int(telemetry["score"])
    if stored:
        # Prefer real telemetry weight
        score = int(round(t_score * 0.7 + h_score * 0.3))
        method = "esp_webhook_blended"
        provider_label = "blended"
    else:
        score = int(round(t_score * 0.55 + h_score * 0.45))
        method = "demo_esp_blended"
        provider_label = "blended"

    score = max(0, min(100, score))
    band = _band(score)
    signals = list(telemetry["signals"]) + [
        f"Mailbox heuristic score: {h_score}",
        f"Combined via {method}",
    ]

    return {
        "ok": True,
        "email": heuristic["email"],
        "activity_score": score,
        "band": band,
        "signals": signals,
        "recommendation": _recommendation(band, has_telemetry=True),
        "method": method,
        "provider": provider_label,
        "validation_status": heuristic["validation_status"],
        "validation_score": heuristic["validation_score"],
        "telemetry": {
            "opens": telemetry["opens"],
            "clicks": telemetry["clicks"],
            "replies": telemetry["replies"],
            "last_engagement_at": telemetry["last_engagement_at"],
            "source": telemetry["source"],
        },
        "disclaimer": (
            "Blended score: ESP engagement telemetry + mailbox-quality heuristic. "
            "Ingest live events via /api/v1/webhooks/engagement when your ESP is connected."
        ),
    }
