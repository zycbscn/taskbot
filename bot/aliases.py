"""任务责任人与企业微信群昵称的对应关系（按团队）。"""

from __future__ import annotations

import json

from database import SessionLocal
from models import Setting

KEY = "assignee_aliases"



def _tid(team_id: int | None) -> int:
    if team_id is not None:
        return int(team_id)
    from bot.context import get_team

    return get_team()

def _key(team_id: int) -> str:
    return f"team:{team_id}:{KEY}"


def _read(session, team_id: int):
    row = session.get(Setting, _key(team_id))
    if row is None and team_id == 1:
        row = session.get(Setting, KEY)
    return row


def get_aliases(team_id: int | None = None) -> dict[str, str]:
    team_id = _tid(team_id)
    with SessionLocal() as session:
        row = _read(session, team_id)
        if not row or not row.value:
            return {}
        try:
            data = json.loads(row.value)
        except (ValueError, TypeError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            str(key).strip(): str(value).strip()
            for key, value in data.items()
            if str(key).strip() and str(value).strip()
        }


def save_aliases(data: dict, team_id: int | None = None) -> dict[str, str]:
    team_id = _tid(team_id)
    cleaned = {
        str(key).strip(): str(value).strip()
        for key, value in (data or {}).items()
        if str(key).strip() and str(value).strip()
    }
    value = json.dumps(cleaned, ensure_ascii=False)
    with SessionLocal() as session:
        setting_key = _key(team_id)
        row = session.get(Setting, setting_key)
        if row is None:
            session.add(Setting(key=setting_key, value=value))
        else:
            row.value = value
        session.commit()
    return cleaned