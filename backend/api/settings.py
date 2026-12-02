from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.config import settings
from backend.core.model_manager import ModelManager
from backend.database.db import get_db
from backend.models.request_models import SettingsRequest
from backend.models.response_models import SettingsResponse
from backend.services.settings_service import SettingsService

router = APIRouter(tags=["Settings"])


@router.post("/settings")
def save_settings(req: SettingsRequest, db: Session = Depends(get_db)):
    SettingsService.save(db, req.api_key, req.model_name, req.use_local_model, req.provider)
    return {"success": True}


@router.get("/settings", response_model=SettingsResponse, response_model_exclude_none=True)
def get_settings(db: Session = Depends(get_db)):
    config = ModelManager.saved_config(db)
    if not config.model and not config.api_key and settings.MODEL_PROVIDER is None and config.provider == "openrouter":
        return {"success": False}
    return {
        "success": True,
        "provider": config.provider,
        "model_name": config.model,
        "has_api_key": bool(config.api_key),
        "use_local_model": config.provider == "ollama",
    }
