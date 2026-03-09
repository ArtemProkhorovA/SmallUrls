from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/smallurl"

    REDIS_URL: str = "redis://localhost:6379/0"

    SECRET_KEY: str = "supersecretkey1234567890abcdef"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # App
    BASE_URL: str = "http://localhost:8000"
    SHORT_CODE_LENGTH: int = 6

    # Cleanup settings
    UNUSED_LINK_TTL_DAYS: int = 30  # дней без использования до автоудаления

    # Cache TTL (seconds)
    CACHE_TTL_REDIRECT: int = 3600       # кэш редиректа
    CACHE_TTL_STATS: int = 300           # кэш статистики
    CACHE_TTL_SEARCH: int = 600          # кэш поиска

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
