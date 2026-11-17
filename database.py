from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

import config

connect_args = {}
if config.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(config.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    from models import CustomField, Task, TaskLog  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate()
    from bot.custom_fields import ensure_seed_fields

    ensure_seed_fields()


def _migrate() -> None:
    with engine.connect() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(tasks)")).fetchall()]
        if cols and "source" not in cols:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN source VARCHAR(128) DEFAULT ''"))
        if cols and "category" not in cols:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN category VARCHAR(128) DEFAULT ''"))
        if cols and "extra_values" not in cols:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN extra_values TEXT DEFAULT '{}'"))
        if cols and "display_no" not in cols:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN display_no INTEGER"))
            conn.execute(text("UPDATE tasks SET display_no = id WHERE display_no IS NULL"))
        if cols and "task_code" not in cols:
            conn.execute(text("ALTER TABLE tasks ADD COLUMN task_code VARCHAR(20) DEFAULT ''"))
            rows = conn.execute(text("SELECT id, created_at FROM tasks WHERE task_code = '' OR task_code IS NULL")).fetchall()
            for row in rows:
                code = ""
                if row[1]:
                    try:
                        from datetime import datetime as _dt
                        if isinstance(row[1], str):
                            dt = _dt.fromisoformat(row[1])
                        else:
                            dt = row[1]
                        code = dt.strftime("%Y%m%d%H%M")
                    except (ValueError, AttributeError):
                        code = ""
                conn.execute(text("UPDATE tasks SET task_code = :code WHERE id = :id"), {"code": code, "id": row[0]})
        conn.commit()
