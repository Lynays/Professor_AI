from backend.database.db import Base
from backend.database.db import engine

import backend.database.models

def init_database():
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_database()