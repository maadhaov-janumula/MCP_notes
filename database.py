"""Async database setup and CRUD helpers for the Notes MCP server."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from loguru import logger
from sqlalchemy import DateTime, ForeignKey, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from config import get_settings

settings = get_settings()

# Configure async SQLAlchemy engine and session factory.
engine = create_async_engine(settings.database_url, echo=False, future=True)
AsyncSessionMaker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    """Base class for SQLAlchemy models."""

    pass


class User(Base):
    """Cached WorkOS user."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workos_user_id: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    notes: Mapped[List["Note"]] = relationship(
        "Note", back_populates="owner", cascade="all, delete-orphan"
    )


class Note(Base):
    """User-owned note."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    owner: Mapped[User] = relationship("User", back_populates="notes")


async def init_db() -> None:
    """Initialize database tables."""
    logger.info("Initializing database...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized.")


async def get_user_by_workos_id(workos_user_id: str) -> Optional[User]:
    """Fetch a local user record by WorkOS user id."""
    async with AsyncSessionMaker() as session:
        stmt = select(User).where(User.workos_user_id == workos_user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_or_create_user(workos_user_id: str, email: Optional[str] = None) -> User:
    """Fetch an existing user or create a new one."""
    async with AsyncSessionMaker() as session:
        stmt = select(User).where(User.workos_user_id == workos_user_id)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        if user:
            return user

        user = User(workos_user_id=workos_user_id, email=email)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def get_notes_for_user(user_id: int) -> List[Note]:
    """Return all notes for the specified user."""
    async with AsyncSessionMaker() as session:
        stmt = select(Note).where(Note.owner_user_id == user_id).order_by(Note.created_at.desc())
        result = await session.execute(stmt)
        notes = result.scalars().all()
        return list(notes)


async def get_note_for_user(note_id: int, user_id: int) -> Optional[Note]:
    """Return a note if it belongs to the given user."""
    async with AsyncSessionMaker() as session:
        stmt = select(Note).where(Note.id == note_id, Note.owner_user_id == user_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def get_note_by_id(note_id: int) -> Optional[Note]:
    """Return a note by id without enforcing ownership."""
    async with AsyncSessionMaker() as session:
        stmt = select(Note).where(Note.id == note_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()


async def create_note_for_user(user_id: int, title: str, body: str) -> Note:
    """Create a new note for the given user."""
    async with AsyncSessionMaker() as session:
        note = Note(owner_user_id=user_id, title=title, body=body)
        session.add(note)
        await session.commit()
        await session.refresh(note)
        return note


async def update_note_for_user(note_id: int, user_id: int, body: str) -> Optional[Note]:
    """Update a user's note body."""
    async with AsyncSessionMaker() as session:
        stmt = select(Note).where(Note.id == note_id, Note.owner_user_id == user_id)
        result = await session.execute(stmt)
        note = result.scalar_one_or_none()
        if note is None:
            return None
        note.body = body
        await session.commit()
        await session.refresh(note)
        return note


async def delete_note_for_user(note_id: int, user_id: int) -> bool:
    """Delete a user's note if it exists."""
    async with AsyncSessionMaker() as session:
        stmt = select(Note).where(Note.id == note_id, Note.owner_user_id == user_id)
        result = await session.execute(stmt)
        note = result.scalar_one_or_none()
        if note is None:
            return False
        await session.delete(note)
        await session.commit()
        return True
