import random
import string
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import (
    cache_manager,
    cache_key_redirect,
    cache_key_stats,
    cache_key_search,
    cache_key_link,
)
from app.config import settings
from app.models.link import Link
from app.schemas.link import LinkCreate, LinkUpdate


def generate_short_code(length: int = settings.SHORT_CODE_LENGTH) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(random.choices(chars, k=length))


def build_short_url(short_code: str) -> str:
    return f"{settings.BASE_URL}/{short_code}"


async def get_link_by_short_code(
    db: AsyncSession, short_code: str, include_inactive: bool = False
) -> Optional[Link]:
    query = select(Link).where(Link.short_code == short_code)
    if not include_inactive:
        query = query.where(Link.is_active == True)
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def create_short_link(
    db: AsyncSession,
    link_data: LinkCreate,
    owner_id: Optional[int] = None,
) -> Link:
    if link_data.custom_alias:
        short_code = link_data.custom_alias
        is_custom = True
        existing = await get_link_by_short_code(db, short_code, include_inactive=True)
        if existing:
            raise ValueError(f"Alias '{short_code}' уже занят")
    else:
        is_custom = False
        for _ in range(10):
            short_code = generate_short_code()
            existing = await get_link_by_short_code(db, short_code, include_inactive=True)
            if not existing:
                break
        else:
            raise RuntimeError("Не удалось сгенерировать уникальный короткий код")

    link = Link(
        short_code=short_code,
        original_url=link_data.original_url,
        owner_id=owner_id,
        expires_at=link_data.expires_at,
        is_custom=is_custom,
        project=link_data.project,
    )
    db.add(link)
    await db.flush()
    await db.refresh(link)
    return link


async def get_original_url_with_cache(
    db: AsyncSession, short_code: str
) -> Optional[str]:
    cache_key = cache_key_redirect(short_code)
    cached = await cache_manager.get(cache_key)
    if cached:
        return cached.get("original_url")

    link = await get_link_by_short_code(db, short_code)
    if not link:
        return None

    if link.expires_at and link.expires_at < datetime.now(timezone.utc):
        await _deactivate_link(db, link)
        return None

    await cache_manager.set(
        cache_key,
        {"original_url": link.original_url},
        ttl=settings.CACHE_TTL_REDIRECT,
    )
    return link.original_url


async def record_click(db: AsyncSession, short_code: str) -> None:
    now = datetime.now(timezone.utc)
    await db.execute(
        update(Link)
        .where(Link.short_code == short_code)
        .values(
            click_count=Link.click_count + 1,
            last_used_at=now,
        )
    )
    await cache_manager.delete(cache_key_stats(short_code))
    await cache_manager.delete(cache_key_link(short_code))


async def get_link_stats(db: AsyncSession, short_code: str) -> Optional[dict]:
    cache_key = cache_key_stats(short_code)
    cached = await cache_manager.get(cache_key)
    if cached:
        return cached

    link = await get_link_by_short_code(db, short_code, include_inactive=True)
    if not link:
        return None

    stats = {
        "short_code": link.short_code,
        "short_url": build_short_url(link.short_code),
        "original_url": link.original_url,
        "created_at": link.created_at.isoformat() if link.created_at else None,
        "expires_at": link.expires_at.isoformat() if link.expires_at else None,
        "click_count": link.click_count,
        "last_used_at": link.last_used_at.isoformat() if link.last_used_at else None,
        "is_active": link.is_active,
        "project": link.project,
        "owner_id": link.owner_id,
    }

    await cache_manager.set(cache_key, stats, ttl=settings.CACHE_TTL_STATS)
    return stats


async def update_link(
    db: AsyncSession, link: Link, update_data: LinkUpdate, owner_id: int
) -> Link:
    if link.owner_id != owner_id:
        raise PermissionError("Недостаточно прав для изменения этой ссылки")

    old_short_code = link.short_code

    if update_data.new_short_code and update_data.new_short_code != link.short_code:
        existing = await get_link_by_short_code(
            db, update_data.new_short_code, include_inactive=True
        )
        if existing:
            raise ValueError(f"Код '{update_data.new_short_code}' уже занят")
        link.short_code = update_data.new_short_code

    if update_data.new_original_url:
        link.original_url = update_data.new_original_url

    if update_data.project is not None:
        link.project = update_data.project

    link.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(link)

    await _invalidate_link_cache(old_short_code)
    if link.short_code != old_short_code:
        await _invalidate_link_cache(link.short_code)

    return link


async def delete_link(db: AsyncSession, link: Link, owner_id: int) -> None:
    if link.owner_id != owner_id:
        raise PermissionError("Недостаточно прав для удаления этой ссылки")

    short_code = link.short_code
    await db.delete(link)
    await db.flush()

    await _invalidate_link_cache(short_code)


async def search_links_by_url(db: AsyncSession, original_url: str) -> list[Link]:
    cache_key = cache_key_search(original_url)
    cached = await cache_manager.get(cache_key)
    if cached:
        return cached

    result = await db.execute(
        select(Link).where(
            and_(Link.original_url == original_url, Link.is_active == True)
        )
    )
    links = result.scalars().all()

    links_data = [
        {
            "short_code": l.short_code,
            "short_url": build_short_url(l.short_code),
            "original_url": l.original_url,
            "created_at": l.created_at.isoformat() if l.created_at else None,
            "click_count": l.click_count,
            "is_active": l.is_active,
        }
        for l in links
    ]

    await cache_manager.set(cache_key, links_data, ttl=settings.CACHE_TTL_SEARCH)
    return links_data


async def get_expired_links_history(db: AsyncSession) -> list[Link]:
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(Link).where(
            or_(
                Link.is_active == False,
                and_(Link.expires_at.isnot(None), Link.expires_at < now),
            )
        ).order_by(Link.expires_at.desc())
    )
    return result.scalars().all()


async def get_links_by_project(db: AsyncSession, project: str) -> list[Link]:
    result = await db.execute(
        select(Link).where(
            and_(
                Link.project == project,
                Link.is_active == True,
            )
        ).order_by(Link.created_at.desc())
    )
    return result.scalars().all()


async def _deactivate_link(db: AsyncSession, link: Link) -> None:
    link.is_active = False
    await db.flush()
    await _invalidate_link_cache(link.short_code)


async def _invalidate_link_cache(short_code: str) -> None:
    await cache_manager.delete(cache_key_redirect(short_code))
    await cache_manager.delete(cache_key_stats(short_code))
    await cache_manager.delete(cache_key_link(short_code))
    await cache_manager.delete_pattern("search:*")
