"""企业微信通报群设置：按团队保存，只向选中的群推送定时通报。"""

from __future__ import annotations

import json

from database import SessionLocal
from models import Setting

KEY = "relay_group_ids"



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


def get_group_ids(team_id: int | None = None) -> list[str]:
    team_id = _tid(team_id)
    with SessionLocal() as session:
        row = _read(session, team_id)
        if not row or not row.value:
            return []
        try:
            data = json.loads(row.value)
        except (ValueError, TypeError):
            return []
        if not isinstance(data, list):
            return []
        return [str(item).strip() for item in data if str(item).strip()]


def save_group_ids(ids: list[str], team_id: int | None = None) -> list[str]:
    team_id = _tid(team_id)
    cleaned: list[str] = []
    for item in ids:
        value = str(item).strip()
        if value and value not in cleaned:
            cleaned.append(value)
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