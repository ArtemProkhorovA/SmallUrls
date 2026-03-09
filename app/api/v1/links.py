from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_optional, get_current_user_required
from app.database import get_db
from app.models.user import User
from app.schemas.link import (
    LinkCreate,
    LinkResponse,
    LinkUpdate,
    LinkStats,
    LinkSearchResult,
    ExpiredLinkInfo,
    UnusedLinkTTLUpdate,
    ProjectLinksResponse,
)
from app.services.links import (
    create_short_link,
    get_link_by_short_code,
    get_original_url_with_cache,
    get_link_stats,
    update_link,
    delete_link,
    search_links_by_url,
    get_expired_links_history,
    get_links_by_project,
    build_short_url,
    record_click,
)
from app.tasks.cleanup import set_unused_ttl_days, get_unused_ttl_days

router = APIRouter(tags=["Links"])


@router.post(
    "/links/shorten",
    response_model=LinkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать короткую ссылку",
    description=(
        "Доступно всем. Зарегистрированный пользователь может передать custom_alias, "
        "expires_at и project. Анонимный пользователь также может создавать ссылки"
    ),
)
async def shorten_link(
    link_data: LinkCreate,
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    owner_id = current_user.id if current_user else None

    try:
        link = await create_short_link(db, link_data, owner_id=owner_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    return LinkResponse(
        id=link.id,
        short_code=link.short_code,
        short_url=build_short_url(link.short_code),
        original_url=link.original_url,
        created_at=link.created_at,
        expires_at=link.expires_at,
        click_count=link.click_count,
        last_used_at=link.last_used_at,
        is_active=link.is_active,
        is_custom=link.is_custom,
        project=link.project,
        owner_id=link.owner_id,
    )


@router.get(
    "/links/search",
    response_model=list[LinkSearchResult],
    summary="Поиск ссылок по оригинальному URL",
)
async def search_links(
    original_url: str = Query(..., description="Оригинальный URL для поиска"),
    db: AsyncSession = Depends(get_db),
):
    results = await search_links_by_url(db, original_url)
    return results


@router.get(
    "/links/expired",
    response_model=list[ExpiredLinkInfo],
    summary="История всех истёкших / деактивированных ссылок",
)
async def expired_links(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user_required),
):
    links = await get_expired_links_history(db)
    return [
        ExpiredLinkInfo(
            short_code=l.short_code,
            original_url=l.original_url,
            created_at=l.created_at,
            expires_at=l.expires_at,
            click_count=l.click_count,
            last_used_at=l.last_used_at,
            owner_id=l.owner_id,
            project=l.project,
        )
        for l in links
    ]


@router.get(
    "/links/projects/{project}",
    response_model=ProjectLinksResponse,
    summary="Получить все ссылки по проекту",
)
async def links_by_project(
    project: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    links = await get_links_by_project(db, project)
    return ProjectLinksResponse(
        project=project,
        total=len(links),
        links=[
            LinkResponse(
                id=l.id,
                short_code=l.short_code,
                short_url=build_short_url(l.short_code),
                original_url=l.original_url,
                created_at=l.created_at,
                expires_at=l.expires_at,
                click_count=l.click_count,
                last_used_at=l.last_used_at,
                is_active=l.is_active,
                is_custom=l.is_custom,
                project=l.project,
                owner_id=l.owner_id,
            )
            for l in links
        ],
    )


@router.get(
    "/links/settings/unused-ttl",
    summary="Получить текущее значение TTL для неиспользуемых ссылок",
)
async def get_unused_ttl(_: User = Depends(get_current_user_required)):
    return {"unused_link_ttl_days": get_unused_ttl_days()}


@router.put(
    "/links/settings/unused-ttl",
    summary="Обновить TTL неиспользуемых ссылок",
)
async def update_unused_ttl(
    body: UnusedLinkTTLUpdate,
    _: User = Depends(get_current_user_required),
):
    set_unused_ttl_days(body.days)
    return {
        "message": f"TTL для неиспользуемых ссылок обновлён до {body.days} дней",
        "unused_link_ttl_days": body.days,
    }


@router.get(
    "/links/{short_code}/stats",
    response_model=LinkStats,
    summary="Статистика по короткой ссылке",
)
async def link_stats(short_code: str, db: AsyncSession = Depends(get_db)):
    stats = await get_link_stats(db, short_code)
    if not stats:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ссылка '{short_code}' не найдена",
        )
    return stats


@router.get(
    "/links/{short_code}",
    summary="Редирект на оригинальный URL",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
)
async def redirect_to_url(short_code: str, db: AsyncSession = Depends(get_db)):
    original_url = await get_original_url_with_cache(db, short_code)
    if not original_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ссылка '{short_code}' не найдена или истекла.",
        )
    await record_click(db, short_code)
    return RedirectResponse(url=original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.delete(
    "/links/{short_code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить короткую ссылку (только владелец)",
)
async def delete_short_link(
    short_code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    link = await get_link_by_short_code(db, short_code, include_inactive=True)
    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ссылка '{short_code}' не найдена",
        )
    try:
        await delete_link(db, link, current_user.id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))


@router.put(
    "/links/{short_code}",
    response_model=LinkResponse,
    summary="Обновить короткую ссылку (только владелец)",
)
async def update_short_link(
    short_code: str,
    update_data: LinkUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_required),
):
    link = await get_link_by_short_code(db, short_code, include_inactive=False)
    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ссылка '{short_code}' не найдена или неактивна",
        )
    try:
        updated_link = await update_link(db, link, update_data, current_user.id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    return LinkResponse(
        id=updated_link.id,
        short_code=updated_link.short_code,
        short_url=build_short_url(updated_link.short_code),
        original_url=updated_link.original_url,
        created_at=updated_link.created_at,
        expires_at=updated_link.expires_at,
        click_count=updated_link.click_count,
        last_used_at=updated_link.last_used_at,
        is_active=updated_link.is_active,
        is_custom=updated_link.is_custom,
        project=updated_link.project,
        owner_id=updated_link.owner_id,
    )


@router.get(
    "/{short_code}",
    summary="Публичный редирект (корневой путь)",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    include_in_schema=False,
)
async def public_redirect(short_code: str, db: AsyncSession = Depends(get_db)):
    original_url = await get_original_url_with_cache(db, short_code)
    if not original_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ссылка '{short_code}' не найдена или истекла.",
        )
    await record_click(db, short_code)
    return RedirectResponse(url=original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
