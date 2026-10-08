from backend.models.response_models import StudentProfileResponse
from datetime import datetime, UTC
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database.db import get_db
from backend.database.models import Profile, StudentProfile
from backend.models.request_models import ProfileUpdateRequest
from backend.services.profile_service import ProfileService

router = APIRouter(prefix="/profile", tags=["Profile"])


@router.get("", response_model=ProfileUpdateRequest)
def get_profile(db: Session = Depends(get_db)):
    profile = db.query(Profile).first()
    defaults = ProfileUpdateRequest().model_dump()
    return {key: getattr(profile, key) or default if profile else default
            for key, default in defaults.items()}


@router.put("")
def update_profile(req: ProfileUpdateRequest, db: Session = Depends(get_db)):
    profile = db.query(Profile).first()
    if profile is None:
        profile = Profile()
        db.add(profile)
    for key, value in req.model_dump().items():
        setattr(profile, key, value)
    profile.updated_at = datetime.now(UTC)
    db.commit()
    return {"success": True}


@router.get("/learning", response_model=StudentProfileResponse)
def get_learning_profile(db: Session = Depends(get_db)):
    return {"profile": ProfileService.data(db.query(StudentProfile).first())}
