"""任务完成审批：非审批人提交，审批人确认后生效。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from database import SessionLocal
from models import STATUS_DONE, STATUS_PENDING, Task, TaskApproval

DEFAULT_APPROVER = "张扬"
APPROVER_KEY = "task_approver"


def get_approver() -> str:
    from models import Setting

    with SessionLocal() as session:
        row = session.get(Setting, APPROVER_KEY)
        if row and row.value.strip():
            return row.value.strip()
    return DEFAULT_APPROVER


def _task_no(task: Task) -> int:
    return task.display_no if task.display_no is not None else task.id


def pending_approval(task_id: int) -> TaskApproval | None:
    with SessionLocal() as session:
        return session.scalar(
            select(TaskApproval)
            .where(TaskApproval.task_id == task_id, TaskApproval.status == "pending")
            .order_by(TaskApproval.id.desc())
        )


def submit_done(task_id: int, requester: str) -> tuple[str, str]:
    """提交完成申请，返回（回复文本，需要@的审批人姓名）。"""
    approver = get_approver()
    name = (requester or "").strip() or "未知成员"
    with SessionLocal() as session:
        task = session.scalar(
            select(Task).where(Task.display_no == task_id, Task.status == STATUS_PENDING)
        )
        if task is None:
            task = session.scalar(select(Task).where(Task.display_no == task_id))
        if task is None:
            task = session.get(Task, task_id)
        if task is None:
            return f"未找到任务 #{task_id}", ""
        if task.status == STATUS_DONE:
            return f"任务 #{_task_no(task)} 已经是完成状态", ""
        existing = session.scalar(
            select(TaskApproval)
            .where(TaskApproval.task_id == task_id, TaskApproval.status == "pending")
            .order_by(TaskApproval.id.desc())
        )
        if existing is not None:
            return (
                f"任务 #{_task_no(task)} 已有待审核申请（申请人：{existing.requester}），等待 {approver} 确认。",
                approver,
            )
        session.add(
            TaskApproval(
                task_id=task.id,
                action="done",
                requester=name,
                status="pending",
                approver=approver,
            )
        )
        session.commit()
        title = (task.title or "")[:40]
    return (
        f"已提交完成申请：#{task_id} {title}\n等待 {approver} 回复「同意 {task_id}」确认后生效。",
        approver,
    )


def decide_done(task_or_no: int, sender: str, approved: bool) -> str:
    approver = get_approver()
    if (sender or "").strip() != approver:
        return f"只有 {approver} 可以审核完成申请。"
    with SessionLocal() as session:
        task = session.scalar(
            select(Task).where(
                Task.display_no == task_or_no, Task.status == STATUS_PENDING
            )
        )
        if task is None:
            task = session.scalar(select(Task).where(Task.display_no == task_or_no))
        if task is None:
            task = session.get(Task, task_or_no)
        if task is None:
            return f"未找到任务 #{task_or_no}"
        record = session.scalar(
            select(TaskApproval)
            .where(TaskApproval.task_id == task.id, TaskApproval.status == "pending")
            .order_by(TaskApproval.id.desc())
        )
        if record is None:
            return f"任务 #{_task_no(task)} 没有待审核的完成申请。"
        record.status = "approved" if approved else "rejected"
        record.decided_at = datetime.now()
        record.approver = approver
        session.commit()
        task_id = task.id
        no = _task_no(task)
        title = (task.title or "")[:40]
        requester = record.requester

    if not approved:
        return f"已拒绝 {requester} 的完成申请：#{no} {title}"

    from bot.service import complete_task

    result = complete_task(task_id)
    return f"已确认完成：#{no} {title}（申请人：{requester}）\n{result}"
