"""后台新增任务后，到企微群通知并 @ 责任人。"""

from __future__ import annotations

import logging

from sqlalchemy import select

from database import SessionLocal
from models import STATUS_PENDING, Task

logger = logging.getLogger(__name__)


def _assignee_key() -> str | None:
    from bot.custom_fields import field_labels

    for key, label in field_labels().items():
        if label in ("责任人", "负责人", "责任人姓名"):
            return key
    return None


def _due_text(task: Task) -> str:
    if not task.due_date:
        return "未设置"
    return task.due_date.strftime("%Y-%m-%d")


def build_new_task_text(task: Task, assignee: str) -> str:
    no = task.display_no if task.display_no is not None else task.id
    title = (task.title or "").strip()
    if len(title) > 200:
        title = title[:200] + "…"
    lines = [
        f"【新增任务】#{no}",
        f"来源：{task.source or '未填写'}",
        f"任务：{title}",
        f"时限：{_due_text(task)}",
    ]
    if assignee:
        lines.append(f"责任人：{assignee}")
    lines.append("请责任人及时跟进，回复「进展 " + str(no) + " 内容」反馈进展。")
    return "\n".join(lines)


def notify_new_task(task_no: int) -> int:
    """按展示编号找到任务并推送；返回发送的群数量。"""
    from bot.relay_bridge import is_enabled, send_at, send_text

    if not is_enabled():
        return 0

    from bot.context import get_team

    team_id = get_team()
    with SessionLocal() as session:
        task = session.scalar(
            select(Task).where(
                Task.display_no == task_no,
                Task.status == STATUS_PENDING,
                Task.team_id == team_id,
            )
        )
        if task is None:
            task = session.scalar(
                select(Task).where(
                    Task.display_no == task_no, Task.team_id == team_id
                )
            )
        if task is None:
            logger.warning("new task notify: task #%s not found", task_no)
            return 0

        assignee = ""
        key = _assignee_key()
        if key:
            from bot.custom_fields import get_extra

            assignee = (get_extra(task).get(key) or "").strip()
        text = build_new_task_text(task, assignee)
        idempotency = f"taskbot-newtask-id{task.id}"

    if assignee:
        sent = send_at(text, [assignee], None, idempotency)
        if sent:
            logger.info("new task #%s notified to %s groups, assignee=%s", task_no, sent, assignee)
            return sent
        logger.info("new task #%s: assignee %s not in any group, fallback to text", task_no, assignee)
    sent = send_text(text, None, idempotency)
    logger.info("new task #%s text notified to %s groups", task_no, sent)
    return sent