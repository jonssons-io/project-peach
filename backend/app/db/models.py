"""SQLAlchemy ORM models. The schema itself is owned by Liquibase (liquibase/changelog/)."""

from sqlalchemy import SmallInteger, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all models."""


class AppStatus(Base):
    """Walking-skeleton status row, seeded by changeset 001-app-status."""

    __tablename__ = "app_status"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
