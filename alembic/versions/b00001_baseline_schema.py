"""Baseline schema: claims, observations, events, reviews, webhooks.

Revision ID: b00001
Revises:
Create Date: 2026-08-26

Existing databases created by ``Base.metadata.create_all`` (the app's
startup path) should be stamped rather than upgraded::

    .venv/Scripts/python -m alembic stamp b00001

Fresh deployments just run the normal ``alembic upgrade head``.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import MetaData

from argus.store.models import Base

revision = "b00001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Baseline = the full current schema. Using create_all against a bound
    # connection keeps this in lockstep with the models and is idempotent for
    # stamped-but-empty DBs; checkfirst avoids touching tables already present.
    bind = op.get_bind()
    metadata = MetaData()
    metadata.reflect(bind=bind)
    Base.metadata.create_all(bind=bind, tables=[t for t in Base.metadata.sorted_tables if t.name not in metadata.tables])


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
