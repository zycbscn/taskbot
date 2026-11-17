import json
from datetime import date, datetime

from sqlalchemy import select

from database import SessionLocal
from models import CustomField, Task

COLUMN_FIELDS = {
    "id": ("序号", False),
    "task_code": ("任务ID", False),
    "source": ("任务来源", True),
    "category": ("分项模块", False),
    "created_at": ("派发日期", False),
    "title": ("任务内容", False),
    "due_date": ("完成时限", True),
    "status": ("完成情况", False),
    "updated_at": ("最后更新", False),
    "done_at": ("完成时间", False),
    "progress_count": ("进展条数", False),
    "progress_log": ("进展记录", False),
}

READONLY_KEYS = {"id", "task_code", "created_at", "status", "updated_at", "done_at", "progress_count", "progress_log"}


def ensure_seed_fields() -> None:
    """确保种子字段存在，但只在首次初始化时创建。
    
    如果用户删除了某个字段，不会自动重新创建。
    通过检查数据库中是否有任何自定义字段来判断是否是首次初始化。
    """
    with SessionLocal() as session:
        # 检查是否已有任何自定义字段
        existing_count = session.query(CustomField).count()
        
        # 如果已经有字段，说明不是首次初始化，不再自动创建
        if existing_count > 0:
            return
        
        # 首次初始化：创建所有种子字段
        for i, (key, (label, required)) in enumerate(COLUMN_FIELDS.items()):
            session.add(
                CustomField(key=key, label=label, required=int(required), sort=i)
            )
        session.commit()


def is_settable(key: str) -> bool:
    return key not in READONLY_KEYS


def list_fields() -> list[dict]:
    with SessionLocal() as session:
        rows = session.scalars(select(CustomField).order_by(CustomField.sort, CustomField.id))
        return [
            {
                "key": f.key,
                "label": f.label,
                "required": bool(f.required),
                "readonly": f.key in READONLY_KEYS,
            }
            for f in rows
        ]


def field_labels() -> dict[str, str]:
    return {f["key"]: f["label"] for f in list_fields()}


def label_to_key() -> dict[str, str]:
    return {f["label"]: f["key"] for f in list_fields()}


def get_field(key: str) -> dict | None:
    for f in list_fields():
        if f["key"] == key:
            return f
    return None


def create_field(label: str, required: bool = False) -> dict:
    label = label.strip()
    if not label or len(label) > 16:
        raise ValueError("字段名称需在 1-16 个字符内")
    with SessionLocal() as session:
        rows = list(session.scalars(select(CustomField)).all())
        if any(f.label == label for f in rows):
            raise ValueError(f"已存在同名字段「{label}」")
        key = None
        for col_key, (col_label, _req) in COLUMN_FIELDS.items():
            if col_label == label and all(f.key != col_key for f in rows):
                key = col_key
                break
        if key is None:
            key = f"cf_{(max([int(f.key[3:]) for f in rows if f.key.startswith('cf_')] or [0]) + 1)}"
        max_sort = max((f.sort for f in rows), default=0)
        field = CustomField(key=key, label=label, required=int(required), sort=max_sort + 1)
        session.add(field)
        session.commit()
        return {
            "key": field.key,
            "label": field.label,
            "required": bool(field.required),
            "readonly": field.key in READONLY_KEYS,
        }


def update_field(key: str, label: str | None = None, required: bool | None = None) -> dict:
    with SessionLocal() as session:
        field = session.scalars(select(CustomField).where(CustomField.key == key)).first()
        if not field:
            raise ValueError("字段不存在")
        if label is not None:
            label = label.strip()
            if not label or len(label) > 16:
                raise ValueError("字段名称需在 1-16 个字符内")
            others = session.scalars(
                select(CustomField).where(CustomField.key != key)
            ).all()
            if any(f.label == label for f in others):
                raise ValueError(f"已存在同名字段「{label}」")
            field.label = label
        if required is not None:
            if field.key in READONLY_KEYS:
                raise ValueError("只读字段不能设置必填")
            field.required = int(required)
        session.commit()
        return {
            "key": field.key,
            "label": field.label,
            "required": bool(field.required),
            "readonly": field.key in READONLY_KEYS,
        }


def delete_field(key: str) -> None:
    with SessionLocal() as session:
        field = session.scalars(select(CustomField).where(CustomField.key == key)).first()
        if not field:
            raise ValueError("字段不存在")
        session.delete(field)
        for task in session.scalars(select(Task)).all():
            values = _load_extra(task)
            if key in values:
                del values[key]
                task.extra_values = json.dumps(values, ensure_ascii=False)
        session.commit()


def reorder_fields(keys: list[str]) -> list[dict]:
    with SessionLocal() as session:
        fields = list(session.scalars(select(CustomField)).all())
        field_map = {f.key: f for f in fields}
        for i, key in enumerate(keys):
            if key in field_map:
                field_map[key].sort = i
        session.commit()
    return list_fields()


def get_extra(task: Task) -> dict:
    return _load_extra(task)


def set_extra(task: Task, key: str, value: str) -> None:
    values = _load_extra(task)
    values[key] = value
    task.extra_values = json.dumps(values, ensure_ascii=False)


def _load_extra(task: Task) -> dict:
    try:
        data = json.loads(task.extra_values or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def field_value(task: Task, key: str, progress_count: int = 0) -> str:
    if key == "id":
        return str(task.display_no if task.display_no is not None else task.id)
    if key == "task_code":
        return task.task_code or ""
    if key == "title":
        return task.title
    if key == "source":
        return task.source or ""
    if key == "category":
        return task.category or ""
    if key == "created_at":
        return task.created_at.strftime("%Y-%m-%d")
    if key == "updated_at":
        return task.updated_at.strftime("%Y-%m-%d %H:%M")
    if key == "due_date":
        return task.due_date.isoformat() if task.due_date else ""
    if key == "done_at":
        return task.done_at.strftime("%Y-%m-%d %H:%M") if task.done_at else ""
    if key == "status":
        return task.status
    if key == "progress_count":
        return str(progress_count)
    if key == "progress_log":
        return get_extra(task).get("progress_log", "")
    return get_extra(task).get(key, "")
