"""SQLAlchemy declarative base. Filename: base.py."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base for all persisted Evolve models."""
