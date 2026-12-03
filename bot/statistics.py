from datetime import date, datetime
from collections import defaultdict

from sqlalchemy import select, extract

from database import SessionLocal
from models import STATUS_CANCELLED, STATUS_DONE, STATUS_PENDING, Task
from bot.custom_fields import get_extra, list_fields


def _find_assignee_field() -> str | None:
    fields = list_fields()
    for f in fields:
        if f["key"] == "assignee" or "责任人" in f["label"] or "负责人" in f["label"]:
            return f["key"]
    return None


def _get_assignee(task: Task) -> str:
    field_key = _find_assignee_field()
    if not field_key:
        return "未分配"
    
    extra = get_extra(task)
    value = extra.get(field_key, "").strip()
    return value or "未分配"


def build_statistics_by_assignee(month: str | None = None) -> dict:
    """
    按责任人统计任务数据
    
    Args:
        month: 可选，格式为 "YYYY-MM"，如 "2026-11"。如果提供，则只统计该月份创建的任务。
    
    Returns:
        包含 rows、summary、date、month 的字典
    """
    today = date.today()
    from bot.context import get_team

    team_id = get_team()
    
    with SessionLocal() as session:
        if month:
            # 解析月份
            try:
                year, month_num = map(int, month.split("-"))
                # 查询指定月份创建的任务
                tasks = list(session.scalars(
                    select(Task).where(
                        extract("year", Task.created_at) == year,
                        extract("month", Task.created_at) == month_num
                    )
                ))
            except (ValueError, AttributeError):
                # 月份格式错误，返回空结果
                tasks = []
        else:
            # 查询所有任务
            tasks = list(session.scalars(select(Task).where(Task.team_id == team_id)))

    stats = defaultdict(lambda: {
        "total": 0,
        "done": 0,
        "pending": 0,
        "completed_late": 0,
        "cancelled": 0,
    })

    for task in tasks:
        assignee = _get_assignee(task)
        stats[assignee]["total"] += 1

        if task.status == STATUS_DONE:
            stats[assignee]["done"] += 1
            if task.completed_late:
                stats[assignee]["completed_late"] += 1
        elif task.status == STATUS_PENDING:
            stats[assignee]["pending"] += 1
        elif task.status == STATUS_CANCELLED:
            stats[assignee]["cancelled"] += 1

    result = []
    for assignee, counts in sorted(stats.items(), key=lambda x: x[1]["total"], reverse=True):
        result.append({
            "assignee": assignee,
            "total": counts["total"],
            "done": counts["done"],
            "pending": counts["pending"],
            "completed_late": counts["completed_late"],
            "cancelled": counts["cancelled"],
        })

    total_all = sum(r["total"] for r in result)
    done_all = sum(r["done"] for r in result)
    pending_all = sum(r["pending"] for r in result)
    completed_late_all = sum(r["completed_late"] for r in result)
    cancelled_all = sum(r["cancelled"] for r in result)

    summary = {
        "assignee": "合计",
        "total": total_all,
        "done": done_all,
        "pending": pending_all,
        "completed_late": completed_late_all,
        "cancelled": cancelled_all,
    }

    return {
        "rows": result,
        "summary": summary,
        "date": today.strftime("%Y-%m-%d"),
        "month": month,
    }
