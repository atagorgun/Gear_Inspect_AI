"""Alembic environment. Migrations run only on a connection supplied by
:func:`gearinspect.persistence.database.migrate` (no alembic.ini, no network)."""

from __future__ import annotations

from alembic import context

from gearinspect.persistence.schema import metadata

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("run migrations through gearinspect.persistence.database.migrate()")

context.configure(connection=connection, target_metadata=metadata, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()
