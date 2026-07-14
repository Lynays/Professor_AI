from fastapi import APIRouter
from fastapi import Depends

from sqlalchemy.orm import Session

from backend.database.db import get_db

from backend.database.models import Profile

from backend.models.request_models import (
    ProfileUpdateRequest
)

router = APIRouter(
    prefix="/profile",
    tags=["Profile"]
)


@router.get("")
def get_profile(

    db: Session = Depends(get_db)

):

    profile = db.query(Profile).first()

    if profile is None:

        profile = Profile()

        db.add(profile)

        db.commit()

        db.refresh(profile)

    return {

        "nickname": profile.nickname,

        "major": profile.major,

        "language": profile.language,

        "difficulty": profile.difficulty,

        "learning_style": profile.learning_style,

        "strengths": profile.strengths,

        "weaknesses": profile.weaknesses

    }


@router.put("")
def update_profile(

    req: ProfileUpdateRequest,

    db: Session = Depends(get_db)

):

    profile = db.query(Profile).first()

    if profile is None:

        profile = Profile()

        db.add(profile)

    profile.nickname = req.nickname

    profile.major = req.major

    profile.language = req.language

    profile.difficulty = req.difficulty

    profile.learning_style = req.learning_style

    profile.strengths = req.strengths

    profile.weaknesses = req.weaknesses

    db.commit()

    db.refresh(profile)

    return {

        "success": True

    }