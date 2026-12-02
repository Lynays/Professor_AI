"""Execution-local model state. Never mutate process-wide environment settings."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from fastapi import HTTPException
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError

from backend.config import ModelProvider, resolve_model_provider, settings
from backend.database.models import Settings

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
API_KEY_LABELS = {"gemini": "Gemini API Key", "openrouter": "OpenRouter API Key"}
_state = ContextVar("professorai_model", default=None)


class ModelProviderError(HTTPException):
    """A service failure that callers can propagate independently of output validation."""


@dataclass(frozen=True)
class ModelConfig:
    provider: ModelProvider
    model: str
    api_key: str = field(repr=False)

    @classmethod
    def from_settings(cls, saved: Settings | None = None):
        if saved is None:
            provider = resolve_model_provider(settings.MODEL_PROVIDER, settings.USE_LOCAL_MODEL)
            model, stored_key = settings.MODEL_NAME, ""
        else:
            provider = resolve_model_provider(saved.provider, bool(saved.use_local_model))
            model, stored_key = saved.model_name or "", saved.api_key or ""
        deployment_keys = {"gemini": settings.GEMINI_API_KEY, "openrouter": settings.OPENROUTER_API_KEY}
        api_key = ""
        if provider in deployment_keys:
            api_key = stored_key.strip() or deployment_keys[provider].strip()
        return cls(provider, model.strip(), api_key)

    def key_for(self, provider: ModelProvider) -> str:
        return self.api_key if self.provider == provider else ""


class ModelManager:
    @classmethod
    def configure(cls, api_key: str, model: str, use_local_model: bool, provider: ModelProvider | None = None):
        config = ModelConfig(resolve_model_provider(provider, use_local_model), model.strip(), api_key.strip())
        _state.set((config, None))

    @classmethod
    def saved_config(cls, db) -> ModelConfig:
        return ModelConfig.from_settings(db.query(Settings).first())

    @classmethod
    def configure_saved(cls, db):
        _state.set((cls.saved_config(db), None))

    @classmethod
    def get_llm(cls):
        state = _state.get()
        config, llm = state if state is not None else (ModelConfig.from_settings(), None)
        if not config.model:
            raise HTTPException(400, "请先设置模型名称")
        if llm is None:
            from crewai import LLM

            timeout = settings.MODEL_REQUEST_TIMEOUT_SECONDS
            if config.provider == "ollama":
                llm = LLM(model=f"ollama/{config.model}", base_url=settings.OLLAMA_BASE_URL, timeout=timeout)
            else:
                if not config.api_key:
                    raise HTTPException(400, f"请先设置 {API_KEY_LABELS[config.provider]}")
                if config.provider == "gemini":
                    llm = LLM(model=config.model, provider="openai", api="completions", api_key=config.api_key,
                              base_url=GEMINI_BASE_URL, timeout=timeout)
                else:
                    llm = LLM(model=f"openrouter/{config.model}", api_key=config.api_key,
                              base_url="https://openrouter.ai/api/v1", timeout=timeout)
            _state.set((config, llm))
        return llm

    @staticmethod
    @contextmanager
    def handle_api_errors():
        try:
            yield
        except (APIError, ConnectionError, ValueError) as exc:
            state = _state.get()
            if state is None or state[0].provider != "gemini":
                raise
            # CrewAI wraps SDK model-not-found and connection errors in built-in exceptions.
            error = exc if isinstance(exc, APIError) else exc.__cause__
            if not isinstance(error, APIError):
                raise
            status, detail = 502, "Gemini 请求失败，请检查模型设置或稍后重试"
            if isinstance(error, APIStatusError):
                if error.status_code in (401, 403) or (error.status_code == 400 and "API_KEY_INVALID" in str(error.body)):
                    detail = "Gemini API Key 无效或权限不足，请检查模型设置"
                elif error.status_code == 404:
                    detail = "Gemini 模型不可用，请核对 AI Studio 模型 ID"
                elif error.status_code == 429:
                    status, detail = 429, "Gemini 请求达到速率或配额限制，请稍后重试"
            elif isinstance(error, APITimeoutError):
                status, detail = 504, "Gemini 请求超时，请稍后重试"
            elif isinstance(error, APIConnectionError):
                detail = "无法连接 Gemini API，请检查后端网络或稍后重试"
            raise ModelProviderError(status, detail) from None

    @classmethod
    def reset(cls):
        _state.set(None)
