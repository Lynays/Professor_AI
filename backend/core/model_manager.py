from crewai import LLM

from backend.config import settings


class ModelManager:

    _llm = None

    @classmethod
    def get_llm(cls):

        if cls._llm is not None:
            return cls._llm

        if settings.USE_LOCAL_MODEL:

            cls._llm = LLM(
                model=f"ollama/{settings.MODEL_NAME}",
                base_url=settings.OLLAMA_BASE_URL
            )

        else:

            cls._llm = LLM(
                model=f"openrouter/{settings.MODEL_NAME}",
                api_key=settings.OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1"
            )

        return cls._llm

    @classmethod
    def reset(cls):
        cls._llm = None
    @classmethod
    def configure(
        cls,
        api_key: str,
        model: str,
        use_local_model: bool
    ):

        settings.OPENROUTER_API_KEY = api_key
        settings.MODEL_NAME = model
        settings.USE_LOCAL_MODEL = use_local_model

        cls.reset()