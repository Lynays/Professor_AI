from sqlalchemy.orm import Session

from backend.database.models import Settings


class SettingsService:

    @staticmethod
    def save(
        db: Session,
        api_key: str,
        model_name: str,
        use_local_model: bool
    ):

        setting = db.query(Settings).first()

        if setting is None:

            setting = Settings()

            db.add(setting)

        setting.api_key = api_key
        setting.model_name = model_name
        setting.use_local_model = use_local_model

        db.commit()

        db.refresh(setting)

        return setting

    @staticmethod
    def get(db: Session):

        return db.query(Settings).first()