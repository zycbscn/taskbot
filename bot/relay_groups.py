"""企业微信通报群设置：只向选中的群推送定时通报。"""

from __future__ import annotations

import json

from database import SessionLocal
from models import Setting

KEY = "relay_group_ids"


def get_group_ids() -> list[str]:
    with SessionLocal() as session:
        row = session.get(Setting, KEY)
        if not row or not row.value:
            return []
        try:
            data = json.loads(row.value)
        except (ValueError, TypeError):
            return []
        if not isinstance(data, list):
            return []
        return [str(item).strip() for item in data if str(item).strip()]


def save_group_ids(ids: list[str]) -> list[str]:
    cleaned: list[str] = []
    for item in ids:
        value = str(item).strip()
        if value and value not in cleaned:
            cleaned.append(value)
    value = json.dumps(cleaned, ensure_ascii=False)
    with SessionLocal() as session:
        row = session.get(Setting, KEY)
        if row is None:
            session.add(Setting(key=KEY, value=value))
        else:
            row.value = value
        session.commit()
    return cleaned