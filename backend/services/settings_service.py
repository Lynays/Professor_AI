from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.config import ModelProvider, resolve_model_provider
from backend.core.model_manager import API_KEY_LABELS, ModelConfig
from backend.database.models import Settings


class SettingsService:
    @staticmethod
    def save(db: Session, api_key: str, model_name: str, use_local_model: bool,
             provider: ModelProvider | None = None):
        provider = resolve_model_provider(provider, use_local_model)
        with db.begin():
            # Serialize the read and write so concurrent saves can't reuse stale credentials.
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            setting = db.query(Settings).first()
            stored_key = None
            if provider != "ollama":
                stored_key = api_key.strip() or None
                if stored_key is None:
                    if not ModelConfig.from_settings(setting).key_for(provider):
                        raise HTTPException(422, f"请输入 {API_KEY_LABELS[provider]}")
                    # Keep only a previously saved key. An empty field follows the deployment key.
                    if setting is not None:
                        stored_key = setting.api_key
            if setting is None:
                setting = Settings()
                db.add(setting)
            setting.api_key = stored_key
            setting.model_name = model_name
            setting.provider = provider
            setting.use_local_model = provider == "ollama"
