"""通报渠道设置：全局默认 + 按类别覆盖（按团队）。"""

from __future__ import annotations

import json

from database import SessionLocal
from models import Setting

KEY = "notify_channels"
CATEGORY_KEY = "notify_channels_{}"
CHANNELS = {"feishu": "飞书", "wecom": "企业微信"}
CATEGORIES = {
    "report": "日报通报",
    "reminder": "逾期提醒",
    "statistics": "统计报表",
    "detail": "任务明细",
}
DEFAULT = ["feishu", "wecom"]


def _tid(team_id: int | None) -> int:
    if team_id is not None:
        return int(team_id)
    from bot.context import get_team

    return get_team()


def _key(team_id: int, key: str) -> str:
    return f"team:{team_id}:{key}"


def _read(team_id: int, key: str) -> list[str] | None:
    with SessionLocal() as session:
        row = session.get(Setting, _key(team_id, key))
        if row is None and team_id == 1:
            row = session.get(Setting, key)
        if not row or not row.value:
            return None
        try:
            data = json.loads(row.value)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, list):
            return None
        channels = [str(item) for item in data if str(item) in CHANNELS]
        return channels or None


def _write(team_id: int, key: str, channels: list[str]) -> None:
    value = json.dumps(channels, ensure_ascii=False)
    with SessionLocal() as session:
        setting_key = _key(team_id, key)
        row = session.get(Setting, setting_key)
        if row is None:
            session.add(Setting(key=setting_key, value=value))
        else:
            row.value = value
        session.commit()


def get_notify_channels(team_id: int | None = None) -> list[str]:
    team_id = _tid(team_id)
    return _read(team_id, KEY) or list(DEFAULT)


def save_notify_channels(channels: list[str], team_id: int | None = None) -> list[str]:
    team_id = _tid(team_id)
    cleaned = [str(item) for item in channels if str(item) in CHANNELS]
    if not cleaned:
        raise ValueError("至少需要选择一个通报渠道")
    _write(team_id, KEY, cleaned)
    return cleaned


def get_channels(category: str, team_id: int | None = None) -> list[str]:
    team_id = _tid(team_id)
    if category in CATEGORIES:
        override = _read(team_id, CATEGORY_KEY.format(category))
        if override:
            return override
    return get_notify_channels(team_id)


def save_category_channels(
    category: str, channels: list[str], team_id: int | None = None
) -> list[str]:
    team_id = _tid(team_id)
    if category not in CATEGORIES:
        raise ValueError(f"未知的通报类别：{category}")
    cleaned = [str(item) for item in channels if str(item) in CHANNELS]
    if not cleaned:
        with SessionLocal() as session:
            setting_key = _key(team_id, CATEGORY_KEY.format(category))
            row = session.get(Setting, setting_key)
            if row is not None:
                session.delete(row)
            session.commit()
        return get_channels(category, team_id)
    _write(team_id, CATEGORY_KEY.format(category), cleaned)
    return cleaned


def channel_enabled(name: str, category: str = "", team_id: int | None = None) -> bool:
    team_id = _tid(team_id)
    channels = (
        get_channels(category, team_id) if category else get_notify_channels(team_id)
    )
    return name in channels


def get_all_channels(team_id: int | None = None) -> dict:
    team_id = _tid(team_id)
    return {
        "channels": get_notify_channels(team_id),
        "categories": {key: get_channels(key, team_id) for key in CATEGORIES},
        "labels": dict(CHANNELS),
        "category_labels": dict(CATEGORIES),
    }