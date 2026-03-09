import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, and_, or_, delete

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.link import Link
from app.cache import cache_manager

logger = logging.getLogger(__name__)

_unused_ttl_days: int = settings.UNUSED_LINK_TTL_DAYS


def get_unused_ttl_days() -> int:
    return _unused_ttl_days


def set_unused_ttl_days(days: int) -> None:
    global _unused_ttl_days
    _unused_ttl_days = days
    logger.info(f"Обновлен TTL неиспользуемых ссылок: {days} дней")


async def cleanup_expired_links() -> int:
    now = datetime.now(timezone.utc)
    count = 0

    async with AsyncSessionLocal() as session:
        try:
            result = await session.execute(
                select(Link).where(
                    and_(
                        Link.is_active == True,
                        Link.expires_at.isnot(None),
                        Link.expires_at <= now,
                    )
                )
            )
            links = result.scalars().all()

            for link in links:
                link.is_active = False
                await cache_manager.delete(f"redirect:{link.short_code}")
                await cache_manager.delete(f"stats:{link.short_code}")
                await cache_manager.delete(f"link:{link.short_code}")
                count += 1

            await session.commit()
            if count:
                logger.info(f"Деактивировано {count} истёкших ссылок.")
        except Exception as e:
            await session.rollback()
            logger.error(f"Ошибка при очистке истёкших ссылок: {e}")

    return count


async def cleanup_unused_links() -> int:
    days = get_unused_ttl_days()
    threshold = datetime.now(timezone.utc) - timedelta(days=days)
    count = 0

    async with AsyncSessionLocal() as session:
        try:
            result = await session.execute(
                select(Link).where(
                    and_(
                        Link.is_active == True,
                        or_(
                            and_(
                                Link.last_used_at.is_(None),
                                Link.created_at <= threshold,
                            ),
                            Link.last_used_at <= threshold,
                        ),
                    )
                )
            )
            links = result.scalars().all()

            for link in links:
                link.is_active = False
                await cache_manager.delete(f"redirect:{link.short_code}")
                await cache_manager.delete(f"stats:{link.short_code}")
                await cache_manager.delete(f"link:{link.short_code}")
                count += 1

            await session.commit()
            if count:
                logger.info(f"Деактивировано {count} неиспользуемых ссылок (порог: {days} дней).")
        except Exception as e:
            await session.rollback()
            logger.error(f"Ошибка при очистке неиспользуемых ссылок: {e}")

    return count


def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        cleanup_expired_links,
        trigger="interval",
        minutes=1,
        id="cleanup_expired",
        replace_existing=True,
    )
    scheduler.add_job(
        cleanup_unused_links,
        trigger="interval",
        hours=1,
        id="cleanup_unused",
        replace_existing=True,
    )
    return scheduler
