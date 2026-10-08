"""Execution-local model state. Never mutate process-wide environment settings."""
from contextvars import ContextVar

from backend.config import settings

_state = ContextVar("professorai_model", default=None)


class ModelManager:
    @classmethod
    def configure(cls, api_key: str, model: str, use_local_model: bool):
        _state.set({"api_key": api_key, "model": model,
                    "local": use_local_model, "llm": None})

    @classmethod
    def configure_saved(cls, db):
        from backend.database.models import Settings
        saved = db.query(Settings).first()
        cls.configure(saved.api_key or "" if saved else settings.OPENROUTER_API_KEY,
                      saved.model_name or "" if saved else settings.MODEL_NAME,
                      bool(saved.use_local_model) if saved else settings.USE_LOCAL_MODEL)

    @classmethod
    def get_llm(cls):
        state = _state.get()
        if state is None:
            cls.configure(settings.OPENROUTER_API_KEY, settings.MODEL_NAME,
                          settings.USE_LOCAL_MODEL)
            state = _state.get()
        if not state["model"].strip():
            from fastapi import HTTPException
            raise HTTPException(400, "请先设置模型名称")
        if state["llm"] is None:
            from crewai import LLM
            state = dict(state)
            if state["local"]:
                state["llm"] = LLM(model=f"ollama/{state['model']}",
                                   base_url=settings.OLLAMA_BASE_URL, timeout=settings.MODEL_REQUEST_TIMEOUT_SECONDS)
            else:
                if not state["api_key"]:
                    from fastapi import HTTPException
                    raise HTTPException(400, "请先设置 API Key")
                state["llm"] = LLM(model=f"openrouter/{state['model']}",
                                   api_key=state["api_key"],
                                   base_url="https://openrouter.ai/api/v1", timeout=settings.MODEL_REQUEST_TIMEOUT_SECONDS)
            _state.set(state)
        return state["llm"]

    @classmethod
    def reset(cls):
        _state.set(None)
