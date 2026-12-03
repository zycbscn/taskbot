from __future__ import annotations

from bot.context import get_team, set_team


def _team_filter():
    from models import Task

    return Task.team_id == get_team()

from contextlib import contextmanager
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from database import SessionLocal
from models import STATUS_CANCELLED, STATUS_DONE, STATUS_PENDING, Task, TaskLog
from bot.parser import Command, _extract_due_date


@contextmanager
def _session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _next_display_no(session: Session) -> int:
    from sqlalchemy import func

    result = session.execute(
        select(func.max(Task.display_no)).where(
            Task.status == STATUS_PENDING, _team_filter()
        )
    ).scalar()
    return (result or 0) + 1


def _generate_task_code(session: Session) -> str:
    now = datetime.now()
    base = now.strftime("%Y%m%d%H%M")
    code = base
    suffix = 2
    while session.scalars(select(Task).where(Task.task_code == code, _team_filter())).first():
        code = f"{base}-{suffix}"
        suffix += 1
    return code


def renumber_all(session: Session) -> None:
    session.flush()
    for status in (STATUS_PENDING, STATUS_DONE, STATUS_CANCELLED):
        tasks = list(
            session.scalars(
                select(Task)
                .where(Task.status == status, _team_filter())
                .order_by(Task.created_at, Task.id)
            )
        )
        for i, task in enumerate(tasks, start=1):
            task.display_no = i


def build_help_text() -> str:
    from bot.commands import get_keywords

    kw = get_keywords()

    def w(action: str) -> str:
        return kw[action][0]

    lines = [
        "任务机器人指令（示例）：",
        f"• {w('list')} / {w('all')}：发送全部任务明细（图片）",
        "• 我的任务：查看我负责的任务（图片）",
        f"• {w('detail')} 1：查看任务 1 的详情",
        f"• {w('done')} 1：申请任务1完成闭环，申请交由审核人审批",
        "• 同意 1 / 拒绝 1：审批人确认或驳回完成申请",
        f"• {w('progress')} 1 已上门核查：记录任务 1 的进展",
        f"• {w('supplement')} 1 责任人 张三：补全任务 1 的字段",
        f"• {w('report')}：生成完成情况通报（图片）",
        f"• {w('stats')}：生成统计报表（图片）",
        f"• {w('export')}：导出任务明细表格",
    ]
    return "\n".join(lines)


def _fmt_due(due: date | None) -> str:
    if not due:
        return ""
    return f" 截止 {due.strftime('%m-%d')}"


def _fmt_task(task: Task, today: date) -> str:
    mark = "✅" if task.status == STATUS_DONE else ("⛔" if task.status == STATUS_CANCELLED else "⬜")
    overdue = " ❗已逾期" if task.is_overdue else ""
    no = task.display_no if task.display_no is not None else task.id
    return f"{mark} #{no} {task.title}{_fmt_due(task.due_date)}{overdue}"


def handle_command(cmd: Command) -> str:
    action = cmd.action
    if action == "help":
        return build_help_text()
    if action == "list":
        return list_tasks(only_pending=True)
    if action == "all":
        return list_tasks(only_pending=False)
    if action == "report":
        return build_report_text()
    if action == "stats":
        return "请使用湛卢 IDE 发送统计报表"
    if action == "add":
        return add_task(cmd.text, cmd.due_date)
    if action == "add_structured":
        return add_task_structured(cmd.extra)
    if action == "supplement":
        return supplement_task(cmd.task_id, cmd.supp_field, cmd.text, cmd.due_date)
    if action == "done":
        if len(cmd.task_ids) > 1:
            return batch_complete_tasks(cmd.task_ids)
        return complete_task(cmd.task_id)
    if action == "cancel":
        return "取消任务已停用，请在任务后台操作。"
    if action == "progress":
        return record_progress(cmd.task_id, cmd.text)
    if action == "detail":
        return task_detail(cmd.task_id)
    return build_help_text()


def add_task(title: str, due_date: date | None) -> str:
    with _session() as session:
        task = Task(title=title, due_date=due_date, team_id=get_team(), display_no=_next_display_no(session), task_code=_generate_task_code(session))
        session.add(task)
        session.flush()
        session.add(TaskLog(task_id=task.id, action="created", content=title))
        task_id = task.display_no
    due_txt = f"，截止 {due_date.strftime('%Y-%m-%d')}" if due_date else ""
    return f"已记录任务 #{task_id}：{title}{due_txt}"


def add_task_structured(fields: dict | None = None) -> str:
    from bot.custom_fields import field_labels, is_settable, list_fields, set_extra

    fields = fields or {}
    labels = field_labels()
    title_label = labels.get("title", "任务内容")

    title = fields.get("title", "").strip()
    if not title:
        template = "\n".join(
            f"{f['label']}：" for f in list_fields() if is_settable(f["key"])
        )
        return f"缺少「{title_label}」，请按格式完整填报：\n{template}"

    source = fields.get("source", "").strip()
    category = fields.get("category", "").strip()
    due_text = fields.get("due_date", "").strip()
    due_date = None
    if due_text:
        _, due_date = _extract_due_date(due_text, date.today())

    extra = {
        k: v
        for k, v in fields.items()
        if k not in ("title", "source", "category", "due_date") and is_settable(k)
    }

    with _session() as session:
        task = Task(title=title, source=source, category=category, due_date=due_date, team_id=get_team(), display_no=_next_display_no(session), task_code=_generate_task_code(session))
        session.add(task)
        session.flush()
        for key, value in extra.items():
            set_extra(task, key, value)
        session.add(
            TaskLog(
                task_id=task.id,
                action="created",
                content=f"来源：{source or '未填'}；内容：{title}",
            )
        )
        task_id = task.display_no

    lines = [f"已登记任务 #{task_id}"]
    for key in ("title", "source", "category", "due_date"):
        if key not in labels:
            continue
        value = (
            title
            if key == "title"
            else source if key == "source"
            else category if key == "category"
            else (due_date.strftime("%Y-%m-%d") if due_date else "")
        )
        lines.append(f"{labels[key]}：{value or '—'}")
    lines.append(f"{labels.get('created_at', '派发日期')}：{date.today().strftime('%Y-%m-%d')}")
    for key, value in extra.items():
        lines.append(f"{labels.get(key, key)}：{value}")

    filled = dict(fields)
    if due_date:
        filled["due_date"] = due_date.isoformat()
    missing = []
    missing_names = []
    for f in list_fields():
        if not f["required"] or not is_settable(f["key"]):
            continue
        if not filled.get(f["key"]):
            missing_names.append(f["label"])
            missing.append(f"补充 {task_id} {f['label']} ＜内容＞")
    if missing:
        lines.append("⚠️ 填报不完整，缺：「" + "、".join(missing_names) + "」")
        lines.append("请回复以下指令补全：")
        lines.extend(missing)
    else:
        lines.append("✅ 字段填报完整")
    return "\n".join(lines)


def supplement_task(
    task_id: int | None,
    key: str,
    text: str,
    due_date: date | None,
) -> str:
    from bot.custom_fields import field_labels, set_extra

    labels = field_labels()
    label = labels.get(key, key)
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        no = task.display_no if task.display_no is not None else task.id
        if key == "title":
            if not text:
                return f"请提供内容，格式：补充 {no} {label} ＜内容＞"
            task.title = text
            session.add(
                TaskLog(task_id=task.id, action="supplement", content=f"补全{label}：{text}")
            )
            return f"任务 #{no} 的「{label}」已补全：{text}"
        if key == "source":
            if not text:
                return f"请提供内容，格式：补充 {no} {label} ＜内容＞"
            task.source = text
            session.add(
                TaskLog(task_id=task.id, action="supplement", content=f"补全{label}：{text}")
            )
            return f"任务 #{no} 的「{label}」已补全：{text}"
        if key == "due_date":
            if not due_date:
                return f"未识别出时限，请用：明天 / 周五 / 下周一 / 2026-09-05 等写法，格式：补充 {no} {label} ＜时限＞"
            task.due_date = due_date
            session.add(
                TaskLog(
                    task_id=task.id,
                    action="supplement",
                    content=f"补全{label}：{due_date.isoformat()}",
                )
            )
            return f"任务 #{no} 的「{label}」已补全：{due_date.strftime('%Y-%m-%d')}"
        if not text:
            return f"请提供内容，格式：补充 {no} {label} ＜内容＞"
        set_extra(task, key, text)
        session.add(
            TaskLog(task_id=task.id, action="supplement", content=f"补全{label}：{text}")
        )
        return f"任务 #{no} 的「{label}」已补全：{text}"


def _get_task(session: Session, task_id: int | None) -> Task | None:
    if task_id is None:
        return None
    task = session.scalars(
        select(Task).where(Task.display_no == task_id, Task.status == STATUS_PENDING, _team_filter())
    ).first()
    if task:
        return task
    task = session.scalars(
        select(Task).where(Task.display_no == task_id, _team_filter())
    ).first()
    if task:
        return task
    task = session.get(Task, task_id)
    if task is not None and task.team_id != get_team():
        return None
    return task


def complete_task(task_id: int | None) -> str:
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        if task.status == STATUS_DONE:
            return f"任务 #{task_id} 已经是完成状态"
        task.status = STATUS_DONE
        task.done_at = datetime.now()
        
        # 检查是否逾期完成
        no = task.display_no if task.display_no is not None else task.id
        if task.due_date and task.done_at.date() > task.due_date:
            overdue_days = (task.done_at.date() - task.due_date).days
            log_content = f"标记完成（逾期{overdue_days}天）"
            result_msg = f"任务 #{no}「{task.title}」已完成 ✅（逾期{overdue_days}天）"
        else:
            log_content = "标记完成"
            result_msg = f"任务 #{no}「{task.title}」已完成 ✅"
        
        session.add(TaskLog(task_id=task.id, action="completed", content=log_content))
        renumber_all(session)
        return result_msg


def cancel_task(task_id: int | None) -> str:
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        task.status = STATUS_CANCELLED
        session.add(TaskLog(task_id=task.id, action="cancelled", content="任务关闭"))
        no = task.display_no if task.display_no is not None else task.id
        renumber_all(session)
        return f"任务 #{no}「{task.title}」已关闭"


def batch_complete_tasks(task_ids: list[int]) -> str:
    """批量完成任务"""
    results = []
    with _session() as session:
        for task_id in task_ids:
            task = _get_task(session, task_id)
            if not task:
                results.append(f"#{task_id}: 未找到")
                continue
            if task.status == STATUS_DONE:
                no = task.display_no if task.display_no is not None else task.id
                results.append(f"#{no}: 已是完成状态")
                continue
            task.status = STATUS_DONE
            task.done_at = datetime.now()
            no = task.display_no if task.display_no is not None else task.id
            
            # 检查是否逾期完成
            if task.due_date and task.done_at.date() > task.due_date:
                overdue_days = (task.done_at.date() - task.due_date).days
                log_content = f"标记完成（逾期{overdue_days}天）"
                results.append(f"#{no}: 已完成 ✅（逾期{overdue_days}天）")
            else:
                log_content = "标记完成"
                results.append(f"#{no}: 已完成 ✅")
            
            session.add(TaskLog(task_id=task.id, action="completed", content=log_content))
        renumber_all(session)
    return "批量完成结果：\n" + "\n".join(results)


def batch_cancel_tasks(task_ids: list[int]) -> str:
    """批量关闭任务"""
    results = []
    with _session() as session:
        for task_id in task_ids:
            task = _get_task(session, task_id)
            if not task:
                results.append(f"#{task_id}: 未找到")
                continue
            task.status = STATUS_CANCELLED
            session.add(TaskLog(task_id=task.id, action="cancelled", content="任务关闭"))
            no = task.display_no if task.display_no is not None else task.id
            results.append(f"#{no}: 已关闭")
        renumber_all(session)
    return "批量关闭结果：\n" + "\n".join(results)


def delete_task(task_id: int | None) -> str:
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        no = task.display_no if task.display_no is not None else task.id
        title = task.title
        session.delete(task)
        renumber_all(session)
        return f"任务 #{no}「{title}」已删除"


def update_task_field(task_id: int, key: str, value: str) -> str:
    from bot.custom_fields import field_labels, set_extra, READONLY_KEYS

    if key in READONLY_KEYS:
        return f"字段「{key}」不可编辑"

    with _session() as session:
        task = session.get(Task, task_id)
        if not task:
            return f"未找到任务 #{task_id}"

        labels = field_labels()
        label = labels.get(key, key)

        if key == "title":
            task.title = value
        elif key == "source":
            task.source = value
        elif key == "category":
            task.category = value
        elif key == "due_date":
            if value:
                try:
                    task.due_date = date.fromisoformat(value)
                except ValueError:
                    return f"日期格式错误：{value}"
            else:
                task.due_date = None
        else:
            set_extra(task, key, value)

        session.add(TaskLog(task_id=task.id, action="updated", content=f"更新{label}：{value}"))
        return f"任务 #{task.display_no}「{task.title}」的「{label}」已更新"


def create_task_from_web(fields: dict) -> dict:
    from bot.custom_fields import field_labels, is_settable, list_fields, set_extra

    labels = field_labels()
    title = fields.get("title", "").strip()
    if not title:
        raise ValueError(f"缺少「{labels.get('title', '任务内容')}」")

    source = fields.get("source", "").strip()
    category = fields.get("category", "").strip()
    due_text = fields.get("due_date", "").strip()
    due_date = None
    if due_text:
        try:
            due_date = date.fromisoformat(due_text)
        except ValueError:
            raise ValueError(f"日期格式错误：{due_text}")

    with _session() as session:
        task = Task(
            title=title,
            source=source,
            category=category,
            due_date=due_date,
            team_id=get_team(),
            display_no=_next_display_no(session),
            task_code=_generate_task_code(session)
        )
        session.add(task)
        session.flush()

        for key, value in fields.items():
            if key in ("title", "source", "category", "due_date"):
                continue
            if is_settable(key) and value:
                set_extra(task, key, value)

        session.add(TaskLog(task_id=task.id, action="created", content=f"后台创建：{title}"))
        task_id = task.display_no
        task_code = task.task_code

    return {"id": task_id, "task_code": task_code, "title": title}


def record_progress(task_id: int | None, content: str) -> str:
    from bot.custom_fields import get_extra, set_extra

    if not content:
        return f"请提供推进内容，格式：进展 {task_id} ＜内容＞"
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        no = task.display_no if task.display_no is not None else task.id
        session.add(TaskLog(task_id=task.id, action="progress", content=content))
        today = date.today()
        date_prefix = f"{today.month}.{today.day}-"
        existing = get_extra(task).get("progress_log", "")
        new_entry = f"{date_prefix} {content}"
        if existing:
            updated = existing + "\n" + new_entry
        else:
            updated = new_entry
        set_extra(task, "progress_log", updated)
        return f"已记录任务 #{no} 的推进情况：{new_entry}"


def task_detail(task_id: int | None) -> str:
    with _session() as session:
        task = _get_task(session, task_id)
        if not task:
            return f"未找到任务 #{task_id}"
        lines = [_fmt_task(task, date.today())]
        if task.detail:
            lines.append(f"描述：{task.detail}")
        logs = [log for log in task.logs if log.action in ("progress", "completed")]
        if logs:
            lines.append("推进记录：")
            for log in logs[-10:]:
                lines.append(f"  [{log.created_at.strftime('%m-%d %H:%M')}] {log.content}")
        return "\n".join(lines)


def list_tasks(only_pending: bool = True) -> str:
    today = date.today()
    with _session() as session:
        stmt = select(Task).where(_team_filter()).order_by(Task.display_no, Task.id)
        if only_pending:
            stmt = stmt.where(Task.status == STATUS_PENDING)
        tasks = list(session.scalars(stmt))
    if not tasks:
        return "当前没有未完成任务 🎉" if only_pending else "暂无任务"
    header = "未完成任务" if only_pending else "全部任务"
    lines = [f"{header}（{len(tasks)}）："]
    lines.extend(_fmt_task(t, today) for t in tasks)
    return "\n".join(lines)


def _collect_report(assignee: str | None = None) -> dict:
    from sqlalchemy import func

    today = date.today()
    with _session() as session:
        pending = list(
            session.scalars(select(Task).where(Task.status == STATUS_PENDING, _team_filter()).order_by(Task.display_no, Task.id))
        )
        day_ago = datetime.now() - timedelta(days=1)
        done_recent = list(
            session.scalars(
                select(Task).where(Task.status == STATUS_DONE, Task.done_at >= day_ago, _team_filter()).order_by(Task.display_no, Task.id)
            )
        )
        progress_counts = dict(
            session.execute(
                select(TaskLog.task_id, func.count(TaskLog.id))
                .where(TaskLog.action == "progress")
                .group_by(TaskLog.task_id)
            ).all()
        )

    if assignee:
        from bot.custom_fields import get_extra
        from bot.statistics import _find_assignee_field

        key = _find_assignee_field()

        def _match(task: Task) -> bool:
            if not key:
                return False
            value = (get_extra(task).get(key) or "").strip()
            if not value:
                return False
            return value == assignee or assignee in value or value in assignee

        pending = [task for task in pending if _match(task)]
        done_recent = [task for task in done_recent if _match(task)]
    return {
        "today": today,
        "pending": pending,
        "overdue": [t for t in pending if t.is_overdue],
        "due_today": [t for t in pending if t.due_date == today],
        "upcoming": [
            t
            for t in pending
            if t.due_date and t.due_date > today
        ],
        "no_due": [t for t in pending if not t.due_date],
        "done_recent": done_recent,
        "progress_counts": progress_counts,
    }


def _days_overdue(task: Task, today: date) -> int:
    return (today - task.due_date).days if task.due_date else 0


def _md_task(task: Task, today: date, color: str | None = None) -> str:
    due = ""
    if task.due_date:
        due = f" · 截止 {task.due_date.strftime('%m-%d')}"
    if task.is_overdue:
        due = f" · 逾期 {_days_overdue(task, today)} 天"
    no = task.display_no if task.display_no is not None else task.id
    line = f"#{no} {task.title}{due}"
    return f'<font color="{color}">{line}</font>' if color else line


def _disp_width(s: str) -> int:
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in s)


def _pad(s: str, width: int) -> str:
    return s + "\u00a0" * max(width - _disp_width(s), 0)


def _truncate(s: str, max_width: int) -> str:
    width = 0
    out = []
    for ch in s:
        cw = 2 if ord(ch) > 0x2E7F else 1
        if width + cw > max_width - 1:
            out.append("…")
            break
        out.append(ch)
        width += cw
    return "".join(out)


def _task_cell(task: Task, key: str, status_txt: str, today: date, progress_count: int) -> str:
    from bot.custom_fields import field_value

    if key == "status":
        return status_txt
    if key in ("created_at", "updated_at"):
        return getattr(task, key).strftime("%m-%d")
    if key == "due_date":
        return task.due_date.strftime("%m-%d") if task.due_date else "—"
    if key == "done_at":
        return task.done_at.strftime("%m-%d") if task.done_at else "—"
    value = field_value(task, key, progress_count)
    return value or "—"


def _report_table(d: dict, sections: set, columns: list[str]) -> list[str]:
    today = d["today"]
    progress_counts = d.get("progress_counts", {})
    rows: list[tuple[Task, str]] = []
    if "overdue" in sections:
        rows.extend((t, "❗逾期") for t in d["overdue"])
    if "due_today" in sections:
        rows.extend((t, "今日到期") for t in d["due_today"])
    if "upcoming" in sections:
        rows.extend((t, "未完成") for t in d["upcoming"])
    if "no_due" in sections:
        rows.extend((t, "未完成") for t in d["no_due"])
    if not rows:
        return []
    rows.sort(key=lambda r: (r[0].display_no or 999999, r[0].id))

    from bot.custom_fields import field_labels

    labels = field_labels()
    header = tuple(labels.get(c, c) for c in columns)
    data = []
    for t, status_txt in rows:
        data.append(
            tuple(
                _truncate(_task_cell(t, c, status_txt, today, progress_counts.get(t.id, 0)), 16)
                for c in columns
            )
        )
    widths = [
        max(_disp_width(header[i]), *(_disp_width(r[i]) for r in data))
        for i in range(len(header))
    ]
    lines = [" ".join(_pad(h, widths[i]) for i, h in enumerate(header))]
    lines.append(" ".join("—" * w for w in widths))
    lines.extend(" ".join(_pad(c, widths[i]) for i, c in enumerate(row)) for row in data)
    return lines


def _report_detail_lines(d: dict, sections: set, columns: list[str]) -> list[str]:
    lines: list[str] = []
    table = _report_table(d, sections, columns)
    if table:
        lines.append("")
        lines.extend(table)
    if d["done_recent"] and "done_recent" in sections:
        lines.append("")
        lines.append(f'<font color="info">**✅ 近 24 小时已完成（{len(d["done_recent"])}）**</font>')
        lines.extend(f'> <font color="info">#{t.display_no if t.display_no is not None else t.id} {t.title}</font>' for t in d["done_recent"])
    return lines


def build_report_table_data(settings: dict | None = None) -> dict:
    from bot.custom_fields import field_labels
    from bot.settings import get_settings

    settings = settings or get_settings()
    sections = set(settings["report_sections"])
    columns = settings["report_columns"]
    d = _collect_report()
    today = d["today"]
    progress_counts = d.get("progress_counts", {})
    labels = field_labels()

    rows_data: list[tuple[Task, str, str]] = []
    if "overdue" in sections:
        rows_data.extend((t, "❗逾期", "overdue") for t in d["overdue"])
    if "due_today" in sections:
        rows_data.extend((t, "今日到期", "due_today") for t in d["due_today"])
    if "upcoming" in sections:
        rows_data.extend((t, "未完成", "upcoming") for t in d["upcoming"])
    if "no_due" in sections:
        rows_data.extend((t, "未完成", "no_due") for t in d["no_due"])
    rows_data.sort(key=lambda r: (r[0].display_no or 999999, r[0].id))

    headers = [labels.get(c, c) for c in columns]
    rows = []
    for t, status_txt, category in rows_data:
        row = []
        for c in columns:
            row.append(_task_cell(t, c, status_txt, today, progress_counts.get(t.id, 0)))
        rows.append({"cells": row, "category": category})

    done_rows = []
    if d["done_recent"] and "done_recent" in sections:
        for t in d["done_recent"]:
            row = []
            for c in columns:
                row.append(_task_cell(t, c, "✅完成", today, progress_counts.get(t.id, 0)))
            done_rows.append(row)

    return {
        "headers": headers,
        "rows": rows,
        "done_rows": done_rows,
        "summary": {
            "pending": len(d["pending"]),
            "done_recent": len(d["done_recent"]),
            "overdue": len(d["overdue"]),
            "date": today.strftime("%Y-%m-%d"),
        },
    }


def build_report_feishu_card(settings: dict | None = None) -> dict:
    data = build_report_table_data(settings)
    s = data["summary"]
    headers = data["headers"]
    rows = data["rows"]
    done_rows = data["done_rows"]

    summary_md = (
        f"📅 **{s['date']}**\n\n"
        f"📊 未完成 **{s['pending']}** · 近24h完成 **{s['done_recent']}** · "
        f"<font color='red'>**逾期 {s['overdue']}**</font>"
    )

    elements: list[dict] = [
        {"tag": "div", "text": {"tag": "lark_md", "content": summary_md}},
        {"tag": "hr"},
    ]

    if headers and rows:
        # 构建 markdown 表格
        table_md = "| " + " | ".join(f"**{h}**" for h in headers) + " |\n"
        table_md += "| " + " | ".join(["---"] * len(headers)) + " |\n"
        
        for r in rows:
            cells = r["cells"]
            category = r["category"]
            # 给状态列加颜色标记
            styled_cells = []
            for i, cell in enumerate(cells):
                if headers[i] == "完成情况":
                    if category == "overdue":
                        styled_cells.append(f"<font color='red'>{cell}</font>")
                    elif category == "due_today":
                        styled_cells.append(f"<font color='orange'>{cell}</font>")
                    else:
                        styled_cells.append(cell)
                else:
                    styled_cells.append(cell)
            table_md += "| " + " | ".join(styled_cells) + " |\n"
        
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": table_md}})
    else:
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "暂无未完成任务"}})

    if done_rows:
        elements.append({"tag": "hr"})
        done_md = f"✅ **近 24 小时已完成（{len(done_rows)}）**\n\n"
        if headers:
            done_md += "| " + " | ".join(f"**{h}**" for h in headers) + " |\n"
            done_md += "| " + " | ".join(["---"] * len(headers)) + " |\n"
            for row in done_rows:
                done_md += "| " + " | ".join(row) + " |\n"
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": done_md}})

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "📋 任务完成情况通报"},
            "template": "blue",
        },
        "elements": elements,
    }


def build_reminder_feishu_card(settings: dict | None = None) -> dict:
    from bot.custom_fields import field_labels
    from bot.settings import get_settings

    settings = settings or get_settings()
    columns = settings["report_columns"]
    d = _collect_report()
    today = d["today"]
    progress_counts = d.get("progress_counts", {})
    labels = field_labels()

    urgent_rows: list[tuple[Task, str, str]] = []
    for t in d["overdue"]:
        urgent_rows.append((t, "❗逾期", "overdue"))
    for t in d["due_today"]:
        urgent_rows.append((t, "今日到期", "due_today"))
    urgent_rows.sort(key=lambda r: (r[0].display_no or 999999, r[0].id))

    if not urgent_rows:
        return None

    headers = [labels.get(c, c) for c in columns]
    summary_md = (
        f"📅 **{today.strftime('%Y-%m-%d')}**\n\n"
        f"<font color='red'>**逾期 {len(d['overdue'])}**</font> · "
        f"<font color='orange'>**今日到期 {len(d['due_today'])}**</font>"
    )

    elements: list[dict] = [
        {"tag": "div", "text": {"tag": "lark_md", "content": summary_md}},
        {"tag": "hr"},
    ]

    # 构建 markdown 表格
    table_md = "| " + " | ".join(f"**{h}**" for h in headers) + " |\n"
    table_md += "| " + " | ".join(["---"] * len(headers)) + " |\n"
    
    for t, status_txt, category in urgent_rows:
        row_cells = []
        for c in columns:
            cell = _task_cell(t, c, status_txt, today, progress_counts.get(t.id, 0))
            if c == "完成情况":
                if category == "overdue":
                    row_cells.append(f"<font color='red'>{cell}</font>")
                else:
                    row_cells.append(f"<font color='orange'>{cell}</font>")
            else:
                row_cells.append(cell)
        table_md += "| " + " | ".join(row_cells) + " |\n"
    
    elements.append({"tag": "div", "text": {"tag": "lark_md", "content": table_md}})

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "⏰ 逾期与今日到期任务提醒"},
            "template": "red",
        },
        "elements": elements,
    }


def _report_footer(d: dict) -> str:
    if not d["pending"]:
        return '<font color="info">所有任务均已完成 🎉</font>'
    return "> 回复「进展 ＜编号＞ ＜内容＞」可反馈推进情况"


def build_report_text(settings: dict | None = None) -> str:
    from bot.settings import get_settings

    settings = settings or get_settings()
    sections = set(settings["report_sections"])
    d = _collect_report()
    today = d["today"]
    pending_n = len(d["pending"])
    done_n = len(d["done_recent"])

    lines = [
        "📋 **任务完成情况通报**",
        f"> 🗓 {today.strftime('%Y-%m-%d')}　未完成 **{pending_n}**　"
        f"近24小时完成 **{done_n}**　逾期 **{len(d['overdue'])}**",
    ]
    lines.extend(_report_detail_lines(d, sections, settings["report_columns"]))
    lines.append("")
    lines.append(_report_footer(d))
    return "\n".join(lines)


def has_urgent_tasks() -> bool:
    d = _collect_report()
    return bool(d["overdue"] or d["due_today"])


def build_overdue_reminder() -> str | None:
    today = date.today()
    with _session() as session:
        pending = list(
            session.scalars(select(Task).where(Task.status == STATUS_PENDING, _team_filter()).order_by(Task.display_no, Task.id))
        )
    urgent = [t for t in pending if t.is_overdue or t.due_date == today]
    if not urgent:
        return None
    lines = ["⏰ 任务提醒：以下任务已逾期或今日到期，请推进："]
    lines.extend(_fmt_task(t, today) for t in urgent)
    lines.append("\n回复「进展 ＜编号＞ ＜内容＞」反馈推进情况。")
    return "\n".join(lines)

def urgent_assignees() -> list[str]:
    """即将到期/逾期任务的责任人姓名列表（用于群内 @）。"""
    from bot.custom_fields import field_labels, field_value

    today = date.today()
    with _session() as session:
        pending = list(
            session.scalars(select(Task).where(Task.status == STATUS_PENDING, _team_filter()))
        )
    urgent = [task for task in pending if task.is_overdue or task.due_date == today]
    if not urgent:
        return []
    labels = field_labels()
    key = next(
        (k for k, label in labels.items() if label in ("责任人", "负责人", "责任人姓名")),
        None,
    )
    if not key:
        return []
    names: list[str] = []
    for task in urgent:
        value = (field_value(task, key) or "").strip()
        if value and value not in names:
            names.append(value)
    return names
def has_assignee_tasks(assignee: str) -> bool:
    """是否存在该责任人的任务（任意状态）。"""
    from bot.custom_fields import get_extra
    from bot.statistics import _find_assignee_field

    name = (assignee or "").strip()
    if not name:
        return False
    key = _find_assignee_field()
    if not key:
        return False
    with _session() as session:
        tasks = list(session.scalars(select(Task).where(_team_filter())))
    for task in tasks:
        value = (get_extra(task).get(key) or "").strip()
        if value and (value == name or name in value or value in name):
            return True
    return False