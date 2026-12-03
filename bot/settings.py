import json
import re

from database import SessionLocal
from models import Setting

REPORT_SECTIONS = {
    "overdue": "逾期任务",
    "due_today": "今日到期任务",
    "upcoming": "未到期任务",
    "no_due": "未设截止日期任务",
    "done_recent": "近24小时已完成",
}

WEEKDAY_LABELS = {
    0: "周一",
    1: "周二",
    2: "周三",
    3: "周四",
    4: "周五",
    5: "周六",
    6: "周日",
}

DEFAULTS = {
    "list_columns": ["id", "source", "created_at", "title", "due_date", "status"],
    "report_sections": list(REPORT_SECTIONS.keys()),
    "report_columns": ["id", "source", "title", "due_date", "status"],
    "report_schedules": [{"type": "daily", "time": "18:00"}],
    "reminder_schedules": [{"type": "daily", "time": "09:30"}],
    "statistics_schedules": [],
    "column_widths": {
        "id": 1.0,
        "source": 1.8,
        "title": 3.0,
        "due_date": 1.5,
        "status": 1.4,
        "created_at": 1.4,
        "updated_at": 1.4,
        "done_at": 1.4,
        "progress_count": 1.0,
        "progress_log": 2.0,
    },
    "column_min_widths": {
        "id": 60,
        "source": 120,
        "title": 200,
        "due_date": 80,
        "status": 80,
        "created_at": 80,
        "updated_at": 80,
        "done_at": 80,
        "progress_count": 60,
        "progress_log": 150,
    },
    "column_max_widths": {
        "id": 500,
        "source": 800,
        "title": 1500,
        "due_date": 500,
        "status": 500,
        "created_at": 500,
        "updated_at": 500,
        "done_at": 500,
        "progress_count": 500,
        "progress_log": 1500,
    },
}

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MONTH_DAY_RE = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


def _valid_field_keys() -> set[str]:
    from bot.custom_fields import field_labels

    return set(field_labels().keys())


def _validate_schedule_entry(entry: dict) -> dict | None:
    if not isinstance(entry, dict):
        return None
    t = entry.get("type")
    time_str = entry.get("time", "")
    if not isinstance(time_str, str) or not _TIME_RE.match(time_str.strip()):
        return None
    time_str = time_str.strip()
    if t == "daily":
        return {"type": "daily", "time": time_str}
    elif t == "weekly":
        # Support new days_of_week array format
        days_of_week = entry.get("days_of_week")
        if isinstance(days_of_week, list) and len(days_of_week) > 0:
            # Validate each day is an integer between 0 and 6
            valid_days = [d for d in days_of_week if isinstance(d, int) and 0 <= d <= 6]
            if valid_days:
                return {"type": "weekly", "time": time_str, "days_of_week": valid_days}
        # Backward compatibility: support legacy day_of_week single value
        dow = entry.get("day_of_week")
        if isinstance(dow, int) and 0 <= dow <= 6:
            return {"type": "weekly", "time": time_str, "days_of_week": [dow]}
        return None
    elif t == "monthly":
        md = entry.get("month_day", "")
        if not isinstance(md, str) or not _MONTH_DAY_RE.match(md.strip()):
            return None
        return {"type": "monthly", "time": time_str, "month_day": md.strip()}
    return None


def _validate_schedules(value: list, default: list) -> list:
    if not isinstance(value, list):
        return list(default)
    cleaned = []
    for entry in value:
        v = _validate_schedule_entry(entry)
        if v:
            cleaned.append(v)
    return cleaned if cleaned else list(default)


def _migrate_old_settings() -> None:
    with SessionLocal() as session:
        # Migrate old string-format times to new schedule format
        for old_key, new_key, default in [
            ("report_times", "report_schedules", DEFAULTS["report_schedules"]),
            ("reminder_times", "reminder_schedules", DEFAULTS["reminder_schedules"]),
        ]:
            old_row = session.get(Setting, old_key)
            new_row = session.get(Setting, new_key)
            if old_row and old_row.value and not new_row:
                try:
                    old_list = json.loads(old_row.value)
                    if isinstance(old_list, list):
                        new_list = []
                        for item in old_list:
                            if isinstance(item, str) and _TIME_RE.match(item.strip()):
                                new_list.append({"type": "daily", "time": item.strip()})
                            elif isinstance(item, dict):
                                v = _validate_schedule_entry(item)
                                if v:
                                    new_list.append(v)
                        if new_list:
                            session.add(Setting(key=new_key, value=json.dumps(new_list)))
                except (ValueError, TypeError):
                    pass
                session.delete(old_row)
                session.commit()

        # Migrate old hour/minute keys
        for old_h, old_m, new_key in [
            ("daily_report_hour", "daily_report_minute", "report_schedules"),
            ("overdue_remind_hour", "overdue_remind_minute", "reminder_schedules"),
        ]:
            rh = session.get(Setting, old_h)
            rm = session.get(Setting, old_m)
            if rh and rm and not session.get(Setting, new_key):
                try:
                    h = int(rh.value) if rh.value else 18 if "report" in new_key else 9
                    m = int(rm.value) if rm.value else 0 if "report" in new_key else 30
                    session.add(Setting(key=new_key, value=json.dumps([{"type": "daily", "time": f"{h:02d}:{m:02d}"}])))
                except (ValueError, TypeError):
                    pass
                session.delete(rh)
                session.delete(rm)
                session.commit()


def _team_key(team_id: int, key: str) -> str:
    return f"team:{team_id}:{key}"


def _read_row(session, team_id: int, key: str):
    row = session.get(Setting, _team_key(team_id, key))
    if row is None and team_id == 1:
        row = session.get(Setting, key)
    return row


def get_settings(team_id: int | None = None) -> dict:
    if team_id is None:
        from bot.context import get_team

        team_id = get_team()
    _migrate_old_settings()
    result = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    with SessionLocal() as session:
        for key in DEFAULTS:
            row = _read_row(session, team_id, key)
            if row and row.value:
                try:
                    result[key] = json.loads(row.value)
                except (ValueError, TypeError):
                    pass
    return _validate(result)


def save_settings(data: dict, team_id: int | None = None) -> dict:
    if team_id is None:
        from bot.context import get_team

        team_id = get_team()
    cleaned = _validate(
        {
            "list_columns": data.get("list_columns", DEFAULTS["list_columns"]),
            "report_sections": data.get("report_sections", DEFAULTS["report_sections"]),
            "report_columns": data.get("report_columns", DEFAULTS["report_columns"]),
            "report_schedules": data.get("report_schedules", DEFAULTS["report_schedules"]),
            "reminder_schedules": data.get("reminder_schedules", DEFAULTS["reminder_schedules"]),
            "statistics_schedules": data.get("statistics_schedules", DEFAULTS["statistics_schedules"]),
            "column_widths": data.get("column_widths", DEFAULTS["column_widths"]),
            "column_min_widths": data.get("column_min_widths", DEFAULTS["column_min_widths"]),
            "column_max_widths": data.get("column_max_widths", DEFAULTS["column_max_widths"]),
        }
    )
    with SessionLocal() as session:
        for key, value in cleaned.items():
            setting_key = _team_key(team_id, key)
            row = session.get(Setting, setting_key)
            if row is None:
                session.add(
                    Setting(key=setting_key, value=json.dumps(value, ensure_ascii=False))
                )
            else:
                row.value = json.dumps(value, ensure_ascii=False)
        session.commit()
    return cleaned


def _validate(data: dict) -> dict:
    valid = _valid_field_keys()
    list_columns = [c for c in data.get("list_columns", []) if c in valid]
    if not list_columns:
        list_columns = list(DEFAULTS["list_columns"])
    report_columns = [c for c in data.get("report_columns", []) if c in valid]
    if not report_columns:
        report_columns = list(DEFAULTS["report_columns"])
    report_sections = [s for s in data.get("report_sections", []) if s in REPORT_SECTIONS]
    report_schedules = _validate_schedules(data.get("report_schedules", []), DEFAULTS["report_schedules"])
    reminder_schedules = _validate_schedules(data.get("reminder_schedules", []), DEFAULTS["reminder_schedules"])
    statistics_schedules = _validate_schedules(data.get("statistics_schedules", []), DEFAULTS["statistics_schedules"])
    raw_widths = data.get("column_widths", {})
    column_widths = {}
    if isinstance(raw_widths, dict):
        for k, v in raw_widths.items():
            if k in valid:
                try:
                    w = float(v)
                    if 0.5 <= w <= 10.0:
                        column_widths[k] = w
                except (ValueError, TypeError):
                    pass
    for k, v in DEFAULTS["column_widths"].items():
        if k not in column_widths and k in valid:
            column_widths[k] = v
    
    raw_min_widths = data.get("column_min_widths", {})
    column_min_widths = {}
    if isinstance(raw_min_widths, dict):
        for k, v in raw_min_widths.items():
            if k in valid:
                try:
                    w = int(v)
                    if 30 <= w <= 1000:
                        column_min_widths[k] = w
                except (ValueError, TypeError):
                    pass
    for k, v in DEFAULTS["column_min_widths"].items():
        if k not in column_min_widths and k in valid:
            column_min_widths[k] = v
    
    raw_max_widths = data.get("column_max_widths", {})
    column_max_widths = {}
    if isinstance(raw_max_widths, dict):
        for k, v in raw_max_widths.items():
            if k in valid:
                try:
                    w = int(v)
                    if 50 <= w <= 5000:
                        column_max_widths[k] = w
                except (ValueError, TypeError):
                    pass
    for k, v in DEFAULTS["column_max_widths"].items():
        if k not in column_max_widths and k in valid:
            column_max_widths[k] = v
    
    return {
        "list_columns": list_columns,
        "report_sections": report_sections,
        "report_columns": report_columns,
        "report_schedules": report_schedules,
        "reminder_schedules": reminder_schedules,
        "statistics_schedules": statistics_schedules,
        "column_widths": column_widths,
        "column_min_widths": column_min_widths,
        "column_max_widths": column_max_widths,
    }
