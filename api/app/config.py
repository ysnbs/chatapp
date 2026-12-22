from pydantic import field_validator
from pydantic_settings import BaseSettings

DEFAULT_SECRET_KEY = "change this secret key"


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://chat:chat@localhost:5432/chat"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = DEFAULT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24

    @field_validator("secret_key")
    @classmethod
    def secret_key_not_empty(cls, v: str) -> str:
        # une variable SECRET_KEY vide signerait les JWT avec une clé vide
        if not v.strip():
            raise ValueError("SECRET_KEY must not be empty")
        return v


settings = Settings()
