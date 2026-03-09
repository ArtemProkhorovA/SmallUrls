from datetime import datetime
from typing import Optional
from pydantic import BaseModel, HttpUrl, Field


class LinkCreate(BaseModel):
    original_url: str = Field(..., description="Оригинальный URL для сокращения")
    custom_alias: Optional[str] = Field(
        None, min_length=3, max_length=50, description="Кастомный алиас (опционально)"
    )
    expires_at: Optional[datetime] = Field(
        None, description="Дата истечения ссылки (UTC)"
    )
    project: Optional[str] = Field(
        None, max_length=100, description="Название проекта для группировки"
    )


class LinkUpdate(BaseModel):
    """Обновление ссылки: можно изменить short_code или original_url."""
    new_short_code: Optional[str] = Field(
        None, min_length=3, max_length=50, description="Новый короткий код"
    )
    new_original_url: Optional[str] = Field(
        None, description="Новый оригинальный URL"
    )
    project: Optional[str] = Field(
        None, max_length=100, description="Проект / группа"
    )


class LinkResponse(BaseModel):
    id: int
    short_code: str
    short_url: str
    original_url: str
    created_at: datetime
    expires_at: Optional[datetime]
    click_count: int
    last_used_at: Optional[datetime]
    is_active: bool
    is_custom: bool
    project: Optional[str]
    owner_id: Optional[int]

    model_config = {"from_attributes": True}


class LinkStats(BaseModel):
    short_code: str
    short_url: str
    original_url: str
    created_at: datetime
    expires_at: Optional[datetime]
    click_count: int
    last_used_at: Optional[datetime]
    is_active: bool
    project: Optional[str]
    owner_id: Optional[int]

    model_config = {"from_attributes": True}


class LinkSearchResult(BaseModel):
    short_code: str
    short_url: str
    original_url: str
    created_at: datetime
    click_count: int
    is_active: bool

    model_config = {"from_attributes": True}


class ExpiredLinkInfo(BaseModel):
    short_code: str
    original_url: str
    created_at: datetime
    expires_at: Optional[datetime]
    click_count: int
    last_used_at: Optional[datetime]
    owner_id: Optional[int]
    project: Optional[str]

    model_config = {"from_attributes": True}


class UnusedLinkTTLUpdate(BaseModel):
    days: int = Field(..., ge=1, le=365, description="Количество дней без использования")


class ProjectLinksResponse(BaseModel):
    project: str
    links: list[LinkResponse]
    total: int
