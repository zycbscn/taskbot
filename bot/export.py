import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, select

from bot.custom_fields import field_labels, field_value, list_fields
from database import SessionLocal
from models import STATUS_CANCELLED, STATUS_DONE, STATUS_PENDING, Task, TaskLog

STATUS_TEXT = {
    STATUS_PENDING: "未完成",
    STATUS_DONE: "已完成",
    STATUS_CANCELLED: "已关闭",
}


def _all_tasks_with_counts():
    with SessionLocal() as session:
        tasks = list(session.scalars(select(Task).order_by(Task.status, Task.display_no, Task.id)))
        counts = dict(
            session.execute(
                select(TaskLog.task_id, func.count(TaskLog.id))
                .where(TaskLog.action == "progress")
                .group_by(TaskLog.task_id)
            ).all()
        )
    return tasks, counts


def _cell(task: Task, key: str, progress_count: int) -> str:
    if key == "status":
        return STATUS_TEXT.get(task.status, task.status)
    return field_value(task, key, progress_count)


def build_detail_text() -> str:
    tasks, counts = _all_tasks_with_counts()
    fields = list_fields()
    labels = field_labels()
    if not tasks:
        return "暂无任务数据。"

    header = tuple(labels.get(f["key"], f["key"]) for f in fields)
    rows = []
    for t in tasks:
        rows.append(tuple(_cell(t, f["key"], counts.get(t.id, 0)) or "—" for f in fields))

    from bot.service import _disp_width, _pad, _truncate

    widths = [
        max(_disp_width(header[i]), *(_disp_width(r[i]) for r in rows))
        for i in range(len(header))
    ]
    lines = [f"📄 **任务数据明细**（{date.today().strftime('%Y-%m-%d')}，共 {len(tasks)} 条）", ""]
    lines.append(" ".join(_pad(h, widths[i]) for i, h in enumerate(header)))
    lines.append(" ".join("—" * w for w in widths))
    lines.extend(" ".join(_pad(c, widths[i]) for i, c in enumerate(row)) for row in rows)
    return "\n".join(lines)


def _write_sheet(ws, tasks: list[Task], fields: list, labels: dict, counts: dict):
    header_fill = PatternFill("solid", fgColor="1F2D3D")
    header_font = Font(color="FFFFFF", bold=True)
    headers = [labels.get(f["key"], f["key"]) for f in fields]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for t in tasks:
        ws.append([_cell(t, f["key"], counts.get(t.id, 0)) for f in fields])

    for i in range(1, len(headers) + 1):
        max_len = len(str(headers[i - 1]))
        for row in ws.iter_rows(min_row=2):
            value = row[i - 1].value
            if value is not None:
                max_len = max(max_len, len(str(value)))
        column_letter = ws.cell(row=1, column=i).column_letter
        ws.column_dimensions[column_letter].width = min(max_len * 2 + 4, 40)
    ws.freeze_panes = "A2"


def _write_statistics_sheet(wb: Workbook, month: str | None = None):
    from bot.statistics import build_statistics_by_assignee

    stats = build_statistics_by_assignee(month=month)
    
    if month:
        sheet_name = f"统计报表（{month}）"
    else:
        sheet_name = "统计报表"
    ws = wb.create_sheet(sheet_name)

    header_fill = PatternFill("solid", fgColor="1F2D3D")
    header_font = Font(color="FFFFFF", bold=True)
    summary_fill = PatternFill("solid", fgColor="E8F5E9")
    summary_font = Font(bold=True)

    headers = ["责任人", "下达任务数", "完成数", "进行中数", "逾期完成数", "已关闭数"]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row in stats["rows"]:
        ws.append([
            row["assignee"],
            row["total"],
            row["done"],
            row["pending"],
            row["completed_late"],
            row["cancelled"],
        ])

    summary = stats["summary"]
    ws.append([
        summary["assignee"],
        summary["total"],
        summary["done"],
        summary["pending"],
        summary["completed_late"],
        summary["cancelled"],
    ])

    last_row = ws.max_row
    for cell in ws[last_row]:
        cell.fill = summary_fill
        cell.font = summary_font

    for i in range(1, len(headers) + 1):
        max_len = len(str(headers[i - 1]))
        for row in ws.iter_rows(min_row=2):
            value = row[i - 1].value
            if value is not None:
                max_len = max(max_len, len(str(value)))
        column_letter = ws.cell(row=1, column=i).column_letter
        ws.column_dimensions[column_letter].width = min(max_len * 2 + 4, 40)
    ws.freeze_panes = "A2"


def build_detail_xlsx(month: str | None = None) -> tuple[bytes, str]:
    tasks, counts = _all_tasks_with_counts()
    fields = list_fields()
    labels = field_labels()

    pending_tasks = [t for t in tasks if t.status == STATUS_PENDING]
    done_tasks = [t for t in tasks if t.status == STATUS_DONE]
    cancelled_tasks = [t for t in tasks if t.status == STATUS_CANCELLED]

    wb = Workbook()

    ws_pending = wb.active
    ws_pending.title = "进行中"
    _write_sheet(ws_pending, pending_tasks, fields, labels, counts)

    ws_done = wb.create_sheet("已完成")
    _write_sheet(ws_done, done_tasks, fields, labels, counts)

    ws_cancelled = wb.create_sheet("已关闭")
    _write_sheet(ws_cancelled, cancelled_tasks, fields, labels, counts)

    _write_statistics_sheet(wb, month=month)

    buf = io.BytesIO()
    wb.save(buf)
    
    if month:
        filename = f"任务明细_{month}_{date.today().strftime('%Y%m%d')}.xlsx"
    else:
        filename = f"任务明细_{date.today().strftime('%Y%m%d')}.xlsx"
    return buf.getvalue(), filename
