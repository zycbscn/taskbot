"""任务责任人与企业微信群昵称的对应关系。"""

from __future__ import annotations

import json

from database import SessionLocal
from models import Setting

KEY = "assignee_aliases"


def get_aliases() -> dict[str, str]:
    with SessionLocal() as session:
        row = session.get(Setting, KEY)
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


def save_aliases(data: dict) -> dict[str, str]:
    cleaned = {
        str(key).strip(): str(value).strip()
        for key, value in (data or {}).items()
        if str(key).strip() and str(value).strip()
    }
    value = json.dumps(cleaned, ensure_ascii=False)
    with SessionLocal() as session:
        row = session.get(Setting, KEY)
        if row is None:
            session.add(Setting(key=KEY, value=value))
        else:
            row.value = value
        session.commit()
    return cleaned
