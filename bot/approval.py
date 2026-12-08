"""任务完成审批：非审批人提交，审批人确认后生效（按团队）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from bot.context import get_team
from database import SessionLocal
from models import STATUS_DONE, STATUS_PENDING, Setting, Task, TaskApproval, Team

DEFAULT_APPROVER = "张扬"
APPROVER_KEY = "task_approver"


def _tid(team_id: int | None) -> int:
    if team_id is not None:
        return int(team_id)
    return get_team()


def get_approver(team_id: int | None = None) -> str:
    team_id = _tid(team_id)
    with SessionLocal() as session:
        team = session.get(Team, team_id)
        if team is not None and (team.approver or "").strip():
            return team.approver.strip()
        for key in (f"team:{team_id}:{APPROVER_KEY}", APPROVER_KEY):
            row = session.get(Setting, key)
            if row and row.value.strip():
                return row.value.strip()
    return DEFAULT_APPROVER


def _task_no(task: Task) -> int:
    return task.display_no if task.display_no is not None else task.id


def _find_task(session, task_id: int, team_id: int) -> Task | None:
    task = session.scalar(
        select(Task).where(
            Task.display_no == task_id,
            Task.status == STATUS_PENDING,
            Task.team_id == team_id,
        )
    )
    if task is None:
        task = session.scalar(
            select(Task).where(Task.display_no == task_id, Task.team_id == team_id)
        )
    if task is None:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != team_id:
            return None
    return task


def pending_approval(task_id: int, team_id: int | None = None) -> TaskApproval | None:
    team_id = _tid(team_id)
    with SessionLocal() as session:
        return session.scalar(
            select(TaskApproval)
            .where(
                TaskApproval.task_id == task_id,
                TaskApproval.team_id == team_id,
                TaskApproval.status == "pending",
            )
            .order_by(TaskApproval.id.desc())
        )


def submit_done(task_id: int, requester: str, team_id: int | None = None) -> tuple[str, str]:
    """提交完成申请，返回（回复文本，需要@的审批人姓名）。"""
    team_id = _tid(team_id)
    approver = get_approver(team_id)
    name = (requester or "").strip() or "未知成员"
    with SessionLocal() as session:
        task = _find_task(session, task_id, team_id)
        if task is None:
            return f"未找到任务 #{task_id}", ""
        if task.status == STATUS_DONE:
            return f"任务 #{_task_no(task)} 已经是完成状态", ""
        existing = session.scalar(
            select(TaskApproval)
            .where(
                TaskApproval.task_id == task.id,
                TaskApproval.team_id == team_id,
                TaskApproval.status == "pending",
            )
            .order_by(TaskApproval.id.desc())
        )
        if existing is not None:
            return (
                f"{name} 已提交完成申请：#{_task_no(task)}（已有申请在审，申请人：{existing.requester}），等待 {approver} 确认。",
                approver,
            )
        session.add(
            TaskApproval(
                team_id=team_id,
                task_id=task.id,
                action="done",
                requester=name,
                status="pending",
                approver=approver,
            )
        )
        session.commit()
        title = (task.title or "")[:40]
        no = _task_no(task)
    return (
        f"{name} 申请完成 #{no} {title}\n等待 {approver} 回复「同意 {no}」确认后生效。",
        approver,
    )


def decide_done(
    task_or_no: int, sender: str, approved: bool, team_id: int | None = None
) -> tuple[str, str]:
    """审批完成申请，返回（回复文本, 需要真实@的申请人姓名）。"""
    team_id = _tid(team_id)
    approver = get_approver(team_id)
    if (sender or "").strip() != approver:
        return f"只有 {approver} 可以审核完成申请。", ""
    with SessionLocal() as session:
        task = _find_task(session, task_or_no, team_id)
        if task is None:
            return f"未找到任务 #{task_or_no}", ""
        record = session.scalar(
            select(TaskApproval)
            .where(
                TaskApproval.task_id == task.id,
                TaskApproval.team_id == team_id,
                TaskApproval.status == "pending",
            )
            .order_by(TaskApproval.id.desc())
        )
        if record is None:
            return f"任务 #{_task_no(task)} 没有待审核的完成申请。", ""
        record.status = "approved" if approved else "rejected"
        record.decided_at = datetime.now()
        record.approver = approver
        session.commit()
        task_id = task.id
        no = _task_no(task)
        title = (task.title or "")[:40]
        requester = record.requester

    if not approved:
        return f"已拒绝 {requester} 的完成申请：#{no} {title}", requester

    from bot.service import complete_task

    result = complete_task(task_id)
    return f"已确认完成：#{no} {title}（申请人：{requester}）\n{result}", requester