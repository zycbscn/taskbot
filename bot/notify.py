"""通报渠道设置：全局默认 + 按类别覆盖（日报/提醒/统计/明细）。"""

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


def _read(key: str) -> list[str] | None:
    with SessionLocal() as session:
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


def _write(key: str, channels: list[str]) -> None:
    value = json.dumps(channels, ensure_ascii=False)
    with SessionLocal() as session:
        row = session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
        session.commit()


def get_notify_channels() -> list[str]:
    return _read(KEY) or list(DEFAULT)


def save_notify_channels(channels: list[str]) -> list[str]:
    cleaned = [str(item) for item in channels if str(item) in CHANNELS]
    if not cleaned:
        raise ValueError("至少需要选择一个通报渠道")
    _write(KEY, cleaned)
    return cleaned


def get_channels(category: str) -> list[str]:
    if category in CATEGORIES:
        override = _read(CATEGORY_KEY.format(category))
        if override:
            return override
    return get_notify_channels()


def save_category_channels(category: str, channels: list[str]) -> list[str]:
    if category not in CATEGORIES:
        raise ValueError(f"未知的通报类别：{category}")
    cleaned = [str(item) for item in channels if str(item) in CHANNELS]
    if not cleaned:
        # 空选择表示跟随全局设置
        with SessionLocal() as session:
            row = session.get(Setting, CATEGORY_KEY.format(category))
            if row is not None:
                session.delete(row)
            session.commit()
        return get_channels(category)
    _write(CATEGORY_KEY.format(category), cleaned)
    return cleaned


def channel_enabled(name: str, category: str = "") -> bool:
    channels = get_channels(category) if category else get_notify_channels()
    return name in channels


def get_all_channels() -> dict:
    return {
        "channels": get_notify_channels(),
        "categories": {key: get_channels(key) for key in CATEGORIES},
        "labels": dict(CHANNELS),
        "category_labels": dict(CATEGORIES),
    }