from sqlalchemy import create_engine, event
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.config import ROOT
from app.models import Base


def connect(sample=False):
    # Fixed separate paths prevent demo data from contaminating a real DB.
    path = ROOT / "data" / ("sample.db" if sample else "naver_trends.db")
    path.parent.mkdir(exist_ok=True)
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"timeout": 30})

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return Session(engine)


def upsert(session, model, values, keys):
    statement = insert(model).values(**values)
    session.execute(statement.on_conflict_do_update(
        index_elements=keys,
        set_={k: getattr(statement.excluded, k) for k in values if k not in keys},
    ))
