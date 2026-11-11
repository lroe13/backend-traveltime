from pathlib import Path

from sqlalchemy import create_engine
from sqlmodel import SQLModel, Session

from misc import config, models  # Import models to register the tables.

engine = None


def init_database():
    global engine

    if engine is not None:
        return

    settings = config.config["app"]
    suffix = "_debug" if settings["debug"] else ""
    directory = Path("db")
    directory.mkdir(exist_ok=True)
    filename = directory / f"{settings['nameDB']}{suffix}.db"
    database = create_engine(f"sqlite:///{filename}", hide_parameters=True)
    SQLModel.metadata.create_all(database)
    engine = database


def get_session():
    if engine is None:
        raise RuntimeError("Database has not been initialized")
    return Session(engine)


def session_dependency():
    with get_session() as session:
        yield session
