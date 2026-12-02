from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings


BASE_DIR = Path(__file__).resolve().parent
ModelProvider = Literal["openrouter", "gemini", "ollama"]


def resolve_model_provider(provider: ModelProvider | None, local: bool) -> ModelProvider:
    return provider or ("ollama" if local else "openrouter")


class Settings(BaseSettings):

    OPENROUTER_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    OPENAI_API_KEY: str = ""

    MODEL_NAME: str = ""
    MODEL_PROVIDER: ModelProvider | None = None

    USE_LOCAL_MODEL: bool = False

    OLLAMA_BASE_URL: str = "http://localhost:11434"

    DATABASE_URL: str = f"sqlite:///{BASE_DIR}/database/professor_ai.db"

    STORAGE_DIR: Path = BASE_DIR / "storage"

    UPLOAD_DIR: Path = STORAGE_DIR / "uploads"

    MARKDOWN_DIR: Path = STORAGE_DIR / "markdown"

    VECTOR_DIR: Path = STORAGE_DIR / "vectors"

    PROFILE_DIR: Path = STORAGE_DIR / "profile"

    MODEL_REQUEST_TIMEOUT_SECONDS: int = 360

    MAX_GENERATION_CONCURRENCY: int = 2
    TASK_TTL_SECONDS: int = 3600
    TASK_CLEANUP_INTERVAL_SECONDS: int = 300
    TASK_CLEANUP_BATCH_SIZE: int = 100

    @field_validator("MODEL_PROVIDER", mode="before")
    @classmethod
    def empty_provider_uses_legacy_default(cls, value):
        return None if value == "" else value

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()

for path in [
    settings.STORAGE_DIR,
    settings.UPLOAD_DIR,
    settings.MARKDOWN_DIR,
    settings.VECTOR_DIR,
    settings.PROFILE_DIR,
]:
    path.mkdir(parents=True, exist_ok=True)
