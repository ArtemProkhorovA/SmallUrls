from datetime import datetime
from typing import Optional
from sqlalchemy import (
    String, DateTime, Integer, ForeignKey, Boolean, Text, func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Link(Base):
    __tablename__ = "links"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    short_code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    original_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)

    # Владелец (может быть None для анонимных пользователей)
    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Метаданные
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Статистика
    click_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Флаги
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Проект / группа
    project: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    # Связь с пользователем
    owner: Mapped[Optional["User"]] = relationship(  # noqa: F821
        "User", back_populates="links"
    )

    def __repr__(self) -> str:
        return f"<Link short_code={self.short_code} original_url={self.original_url[:30]}>"
