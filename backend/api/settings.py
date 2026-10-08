from backend.models.response_models import SettingsResponse
from fastapi import APIRouter
from fastapi import Depends

from sqlalchemy.orm import Session

from backend.database.db import get_db

from backend.models.request_models import SettingsRequest

from backend.services.settings_service import SettingsService

router = APIRouter(tags=["Settings"])


@router.post("/settings")

def save_settings(

    req: SettingsRequest,

    db: Session = Depends(get_db)

):

    SettingsService.save(

        db,

        req.api_key,

        req.model_name,

        req.use_local_model

    )

    return {

        "success": True

    }


@router.get("/settings", response_model=SettingsResponse, response_model_exclude_none=True)

def get_settings(

    db: Session = Depends(get_db)

):

    setting = SettingsService.get(db)

    if setting is None:

        return {

            "success": False

        }

    return {

        "success": True,

        "api_key": setting.api_key,

        "model_name": setting.model_name,

        "use_local_model": setting.use_local_model

    }