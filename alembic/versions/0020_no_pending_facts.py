"""no pending facts: every fact is active until it is deleted

A fact is active from the moment it is written (decisions.md U1), so the facts still
`pending` from before that are confirmed here. Each one gets a `fact_confirmed` event,
appended as the application would append it; no recorded event is changed. The hashes
an event carries are computed as `FactStore` computed them at this revision.

A fact tagged as a role title is refused rather than confirmed: an active role must be
declared by every Profile, which only its user can decide.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-21 21:00:00.000000
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONTENT = (
    "fact_id",
    "meaning",
    "renderings",
    "tags",
    "status",
    "confirmed_at",
    "effective_dates",
    "replaces",
    "resume_style",
    "link_target",
)
_FACTS = sa.table(
    "facts",
    *(sa.column(name) for name in ("user_id", "source", "updated_at", *_CONTENT)),
)
_EVENTS = sa.table(
    "fact_events",
    sa.column("fact_json", postgresql.JSONB()),
    *(
        sa.column(name)
        for name in (
            "id",
            "fact_id",
            "source_file",
            "event_type",
            "from_status",
            "to_status",
            "reason",
            "fact_hash",
            "facts_version",
            "lifecycle_version",
            "created_at",
            "user_id",
        )
    ),
)


def _hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _store_version(rows: list[dict[str, Any]]) -> str:
    facts = [
        {**{name: row[name] for name in _CONTENT}, "source_file": f"base/{row['source']}"}
        for row in sorted(rows, key=lambda row: row["fact_id"])
    ]
    return _hash({"sources": {}, "facts": facts})


def _confirm_pending(connection: sa.Connection, user_id: Any, now: datetime) -> None:
    rows = [
        dict(row)
        for row in connection.execute(sa.select(_FACTS).where(_FACTS.c.user_id == user_id))
        .mappings()
        .all()
    ]
    pending = sorted(
        (row for row in rows if row["status"] == "pending"), key=lambda row: row["fact_id"]
    )
    roles = [row["fact_id"] for row in pending if "historical-title" in row["tags"]]
    if roles:
        raise RuntimeError(
            f"user {user_id} has pending role facts, which no Profile declares: "
            f"{', '.join(roles)}; delete them before upgrading"
        )
    for row in pending:
        row["status"] = "canonical"
        row["confirmed_at"] = row["confirmed_at"] or now.date().isoformat()
        connection.execute(
            sa.update(_FACTS)
            .where(_FACTS.c.user_id == user_id, _FACTS.c.fact_id == row["fact_id"])
            .values(status="canonical", confirmed_at=row["confirmed_at"], updated_at=now)
        )
    facts_version = _store_version([row for row in rows if row["status"] == "canonical"])
    lifecycle_version = _store_version(rows)
    for row in pending:
        source_file = f"base/{row['source']}.json"
        fact = {**{name: row[name] for name in _CONTENT}, "source_file": source_file}
        connection.execute(
            sa.insert(_EVENTS).values(
                id=uuid.uuid4(),
                fact_id=row["fact_id"],
                source_file=source_file,
                event_type="fact_confirmed",
                from_status="pending",
                to_status="canonical",
                reason="confirmed: the pending step was retired",
                fact_json=fact,
                fact_hash=_hash(fact),
                facts_version=facts_version,
                lifecycle_version=lifecycle_version,
                created_at=now,
                user_id=user_id,
            )
        )
    connection.execute(
        sa.text(
            "UPDATE candidate_contexts SET fact_store_version = fact_store_version + 1, "
            "updated_at = :now WHERE user_id = :user_id"
        ),
        {"now": now, "user_id": user_id},
    )


def _replace_check(statuses: tuple[str, ...]) -> None:
    values = ", ".join(f"'{status}'" for status in statuses)
    op.drop_constraint(op.f("ck_facts_status"), "facts", type_="check")
    op.create_check_constraint(op.f("ck_facts_status"), "facts", f"status IN ({values})")


def upgrade() -> None:
    connection = op.get_bind()
    now = datetime.now(UTC)
    users = connection.execute(
        sa.text("SELECT DISTINCT user_id FROM facts WHERE status = 'pending' ORDER BY user_id")
    ).scalars()
    for user_id in users.all():
        _confirm_pending(connection, user_id, now)
    _replace_check(("canonical", "deleted"))


def downgrade() -> None:
    # The confirmed facts stay confirmed: what was recorded is not rewritten.
    _replace_check(("pending", "canonical", "deleted"))
