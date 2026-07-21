"""Declarative base shared by every mapper.

Conventions enforced here so individual models stay terse:

- ``uuid.UUID``  -> Postgres ``UUID`` (as native uuid objects).
- ``datetime``   -> ``TIMESTAMPTZ`` (timezone-aware everywhere).
- ``dict[str, Any]`` -> ``JSONB``.
- Constraint naming convention so Alembic autogenerate produces stable names.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        UUID: PgUUID(as_uuid=True),
        datetime: DateTime(timezone=True),
        # MutableDict so in-place mutations (t.branding["k"] = v) mark the row dirty
        dict[str, Any]: MutableDict.as_mutable(JSONB()),
    }


def str_enum(enum_cls: type[StrEnum], length: int = 20) -> SAEnum:
    """A StrEnum stored as VARCHAR + CHECK (no native PG enum — cheap to evolve).

    The CHECK rejects raw-SQL writes of invalid values that would otherwise
    only blow up at ORM read time.
    """
    return SAEnum(
        enum_cls,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda e: [m.value for m in e],
    )


class TimestampMixin:
    """created_at set by the database; updated_at refreshed by SQLAlchemy on
    ORM updates only (client-side ``onupdate`` — raw SQL bypasses it)."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
