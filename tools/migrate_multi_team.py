"""多团队升级迁移：建 teams 表、任务回填 team_id、配置复制、群绑定默认团队。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

TASK_DB = Path(r"C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf\taskbot.db")
RELAY_DB = Path(r"D:\projects\im-relay\server\data\relay.db")

DEFAULT_CODE = "default"
DEFAULT_NAME = "默认团队"


def has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(
        conn.execute(
            "select name from sqlite_master where type='table' and name=?", (table,)
        ).fetchone()
    )


def migrate_taskbot() -> dict:
    conn = sqlite3.connect(str(TASK_DB))
    result = {}

    conn.execute(
        """
        create table if not exists teams (
            id integer primary key autoincrement,
            code varchar(32) not null unique,
            name varchar(64) default '',
            approver varchar(64) default '张扬',
            enabled integer default 1,
            created_at datetime
        )
        """
    )

    row = conn.execute("select id from teams where code=?", (DEFAULT_CODE,)).fetchone()
    if row is None:
        approver_row = conn.execute(
            "select value from settings where key='task_approver'"
        ).fetchone()
        approver = (approver_row[0] or "张扬").strip() if approver_row else "张扬"
        conn.execute(
            "insert into teams (code, name, approver, enabled, created_at) values (?,?,?,?,datetime('now'))",
            (DEFAULT_CODE, DEFAULT_NAME, approver, 1),
        )
        team_id = conn.execute(
            "select id from teams where code=?", (DEFAULT_CODE,)
        ).fetchone()[0]
    else:
        team_id = row[0]
    result["default_team_id"] = team_id

    for table in ("tasks", "task_approvals"):
        if not has_column(conn, table, "team_id"):
            conn.execute(f"alter table {table} add column team_id integer default 1")
            result[f"{table}_column_added"] = True

    result["tasks_backfilled"] = conn.execute(
        "update tasks set team_id=? where team_id is null", (team_id,)
    ).rowcount
    result["approvals_backfilled"] = conn.execute(
        "update task_approvals set team_id=? where team_id is null", (team_id,)
    ).rowcount

    copied = 0
    for key, value in conn.execute("select key, value from settings").fetchall():
        if key.startswith("team:"):
            continue
        target = f"team:{team_id}:{key}"
        exists = conn.execute("select 1 from settings where key=?", (target,)).fetchone()
        if not exists:
            conn.execute(
                "insert into settings (key, value) values (?, ?)", (target, value)
            )
            copied += 1
    result["settings_copied"] = copied

    conn.commit()
    result["tasks_total"] = conn.execute("select count(1) from tasks").fetchone()[0]
    result["tasks_without_team"] = conn.execute(
        "select count(1) from tasks where team_id is null"
    ).fetchone()[0]
    conn.close()
    return result


def migrate_relay() -> dict:
    conn = sqlite3.connect(str(RELAY_DB))
    result = {}
    conn.execute(
        """
        create table if not exists team_bindings (
            conversation_id varchar(160) primary key,
            team_code varchar(32) default 'default',
            client_uid varchar(128) default '',
            updated_at datetime
        )
        """
    )
    bound = 0
    groups = conn.execute(
        "select conversation_id, client_uid from conversations where conversation_type='group'"
    ).fetchall()
    for conversation_id, client_uid in groups:
        exists = conn.execute(
            "select 1 from team_bindings where conversation_id=?", (conversation_id,)
        ).fetchone()
        if not exists:
            conn.execute(
                "insert into team_bindings (conversation_id, team_code, client_uid, updated_at) "
                "values (?, ?, ?, datetime('now'))",
                (conversation_id, DEFAULT_CODE, client_uid or ""),
            )
            bound += 1
    conn.commit()
    result["groups_total"] = len(groups)
    result["groups_bound"] = bound
    conn.close()
    return result


if __name__ == "__main__":
    task_result = migrate_taskbot()
    relay_result = migrate_relay()
    print(json.dumps({"taskbot": task_result, "relay": relay_result}, ensure_ascii=False, indent=2))