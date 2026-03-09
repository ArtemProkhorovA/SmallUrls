import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import auth, links
from app.cache import cache_manager
from app.config import settings
from app.tasks.cleanup import create_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Запуск приложения")

    scheduler = create_scheduler()
    scheduler.start()
    logger.info("Планировщик задач запущен")
    yield

    scheduler.shutdown(wait=False)
    logger.info("Планировщик остановлен")

    await cache_manager.close()
    logger.info("Соединение с Redis закрыто")


app = FastAPI(
    title="URL Shortener API",
    description=(
        "Сервис сокращения URL с поддержкой кэширования и управления ссылками."
        "Анонимные пользователи могут создавать и переходить по ссылкам."
        "Авторизованные — управлять ими."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(links.router)


@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "ok",
        "base_url": settings.BASE_URL,
        "unused_link_ttl_days": settings.UNUSED_LINK_TTL_DAYS,
    }
