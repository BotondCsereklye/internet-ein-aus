from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def log_action(
    session: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    *,
    entity_id: int | None = None,
    classroom_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_username=actor.username if actor else "system",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        classroom_id=classroom_id,
        details_json=json.dumps(details or {}, ensure_ascii=True, sort_keys=True),
    )
    session.add(entry)
    session.flush()
    return entry
