from pathlib import Path

from app.config import Settings
from app.db import init_db, make_engine, make_sessionmaker
from app.events import EventWriter, fetch_events
from app.models import Event


def test_event_writer_batches_and_persists(tmp_path: Path):
    settings = Settings(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path / 'e.db'}")
    engine = make_engine(settings)
    init_db(engine)
    writer = EventWriter(engine, flush_interval=10, max_batch=2)
    writer.emit(source="model", kind="model.content", request_id="r1", data={"text": "a"})
    writer.emit(source="model", kind="model.content", request_id="r1", data={"text": "b"})
    writer.flush()
    with make_sessionmaker(engine)() as s:
        rows = fetch_events(s)
        assert [r.data["text"] for r in rows] == ["ab"]
        assert rows[0].source == "model"
