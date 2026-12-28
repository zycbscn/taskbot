"""周期工作模块（明细表模式）：
- 固定工作由后台设置模块录入（责任人/工作项/工作内容/执行频次）
- 明细表按责任人分 sheet，一个责任人一个 sheet，表名为责任人名
- sheet 列：序号 / 工作ID / 责任人 / 工作项 / 工作内容 / 执行频次 / 执行记录 / 记录时间 / 是否闭环
- 工作 ID 全局唯一，格式为年月日时分（YYYYMMDDHHmm）
- 责任人按频次在规定时间内完成记录反馈：内容计入执行记录，记录时间自动生成
- 每次变更后从 DB 全量重建 Excel 明细表（数据量小，无状态漂移）
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime

from sqlalchemy import select

from database import SessionLocal
from models import RecurringWork, RecurringWorkLog

logger = logging.getLogger("recurring")

WORKBOOK_HEADERS = ["序号", "工作ID", "责任人", "工作项", "工作内容", "执行频次", "执行记录", "记录时间", "是否闭环"]


def workbook_path() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "周期工作明细表.xlsx")


# ---------------------------------------------------------------- 验证


def _validate_work(data: dict) -> None:
    assignee = str(data.get("assignee") or "").strip()
    work_item = str(data.get("work_item") or "").strip()
    frequency = str(data.get("frequency") or "").strip()
    if not assignee:
        raise ValueError("责任人必填")
    if not work_item:
        raise ValueError("工作项必填")
    if not frequency:
        raise ValueError("执行频次必填")
    if len(assignee) > 64:
        raise ValueError("责任人过长")
    if len(work_item) > 128:
        raise ValueError("工作项过长")
    if len(frequency) > 64:
        raise ValueError("执行频次过长")


# ---------------------------------------------------------------- 工作 ID


def _next_work_id(session) -> str:
    """生成格式为年月日时分的工作 ID；同分钟冲突则顺延到下一分钟。"""
    base = datetime.now().replace(second=0, microsecond=0)
    for offset in range(60 * 24):
        candidate = (base if offset == 0 else _add_minutes(base, offset)).strftime("%Y%m%d%H%M")
        if session.scalar(select(RecurringWork).where(RecurringWork.work_id == candidate)) is None:
            return candidate
    raise ValueError("无法生成唯一工作 ID")


def _add_minutes(dt: datetime, minutes: int) -> datetime:
    from datetime import timedelta

    return dt + timedelta(minutes=minutes)


# ---------------------------------------------------------------- CRUD


def _work_dict(w: RecurringWork, logs: list[RecurringWorkLog]) -> dict:
    return {
        "id": w.id,
        "work_id": w.work_id,
        "assignee": w.assignee,
        "work_item": w.work_item,
        "work_content": w.work_content or "",
        "frequency": w.frequency or "",
        "enabled": bool(w.enabled),
        "records": [
            {
                "content": lg.content,
                "recorded_by": lg.recorded_by,
                "recorded_at": lg.recorded_at.strftime("%Y-%m-%d %H:%M") if lg.recorded_at else "",
            }
            for lg in logs
        ],
        "closed": bool(logs),
        "created_at": w.created_at.strftime("%Y-%m-%d %H:%M") if w.created_at else "",
    }


def list_works(assignee: str | None = None) -> list[dict]:
    with SessionLocal() as session:
        query = select(RecurringWork).order_by(RecurringWork.id)
        if assignee:
            query = query.where(RecurringWork.assignee == assignee)
        works = session.scalars(query).all()
        logs = session.scalars(
            select(RecurringWorkLog).order_by(RecurringWorkLog.recorded_at)
        ).all()
        by_work: dict[int, list] = {}
        for lg in logs:
            by_work.setdefault(lg.work_db_id, []).append(lg)
        return [_work_dict(w, by_work.get(w.id, [])) for w in works]


def create_work(data: dict) -> dict:
    _validate_work(data)
    with SessionLocal() as session:
        dup = session.scalar(
            select(RecurringWork).where(
                RecurringWork.assignee == str(data["assignee"]).strip(),
                RecurringWork.work_item == str(data["work_item"]).strip(),
            )
        )
        if dup is not None:
            raise ValueError("该责任人已存在相同工作项")
        work = RecurringWork(
            work_id=_next_work_id(session),
            assignee=str(data["assignee"]).strip(),
            work_item=str(data["work_item"]).strip(),
            work_content=str(data.get("work_content") or ""),
            frequency=str(data["frequency"]).strip(),
            enabled=1,
        )
        session.add(work)
        session.commit()
        result = _work_dict(work, [])
    rebuild_workbook()
    return result


def update_work(work_db_id: int, data: dict) -> dict:
    with SessionLocal() as session:
        work = session.get(RecurringWork, work_db_id)
        if work is None:
            raise ValueError("工作不存在")
        if "assignee" in data:
            assignee = str(data["assignee"] or "").strip()
            if not assignee:
                raise ValueError("责任人必填")
            dup = session.scalar(
                select(RecurringWork).where(
                    RecurringWork.assignee == assignee,
                    RecurringWork.work_item == (str(data.get("work_item") or work.work_item)).strip(),
                    RecurringWork.id != work_db_id,
                )
            )
            if dup is not None:
                raise ValueError("该责任人已存在相同工作项")
            work.assignee = assignee
        if "work_item" in data:
            work_item = str(data["work_item"] or "").strip()
            if not work_item:
                raise ValueError("工作项必填")
            work.work_item = work_item
        if "work_content" in data:
            work.work_content = str(data.get("work_content") or "")
        if "frequency" in data:
            frequency = str(data["frequency"] or "").strip()
            if not frequency:
                raise ValueError("执行频次必填")
            work.frequency = frequency
        if "enabled" in data:
            work.enabled = 1 if data.get("enabled") else 0
        session.commit()
        logs = session.scalars(
            select(RecurringWorkLog)
            .where(RecurringWorkLog.work_db_id == work_db_id)
            .order_by(RecurringWorkLog.recorded_at)
        ).all()
        result = _work_dict(work, logs)
    rebuild_workbook()
    return result


def delete_work(work_db_id: int) -> None:
    with SessionLocal() as session:
        work = session.get(RecurringWork, work_db_id)
        if work is None:
            raise ValueError("工作不存在")
        session.query(RecurringWorkLog).filter(RecurringWorkLog.work_db_id == work_db_id).delete()
        session.delete(work)
        session.commit()
    rebuild_workbook()


# ---------------------------------------------------------------- 反馈记录


def add_log(work_db_id: int, content: str, recorded_by: str = "后台") -> dict:
    content = (content or "").strip()
    if not content:
        raise ValueError("执行记录内容必填")
    if len(content) > 2000:
        raise ValueError("记录内容过长（上限 2000 字）")
    with SessionLocal() as session:
        work = session.get(RecurringWork, work_db_id)
        if work is None:
            raise ValueError("工作不存在")
        log = RecurringWorkLog(
            work_db_id=work_db_id,
            content=content,
            recorded_by=(recorded_by or "后台")[:64],
        )
        session.add(log)
        session.commit()
        logs = session.scalars(
            select(RecurringWorkLog)
            .where(RecurringWorkLog.work_db_id == work_db_id)
            .order_by(RecurringWorkLog.recorded_at)
        ).all()
        result = _work_dict(work, logs)
    rebuild_workbook()
    return result


# ---------------------------------------------------------------- 明细表（Excel）


def rebuild_workbook() -> str:
    """从 DB 全量重建明细表：一个责任人一个 sheet，表名为责任人名。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    works = [w for w in list_works() if w["enabled"]]
    by_assignee: dict[str, list] = {}
    for w in works:
        by_assignee.setdefault(w["assignee"], []).append(w)

    wb = Workbook()
    default_sheet = wb.active
    wb.remove(default_sheet)
    if not by_assignee:
        summary = wb.create_sheet("明细表")
        summary.append(WORKBOOK_HEADERS)
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    wrap = Alignment(vertical="center", wrap_text=True)
    center = Alignment(horizontal="center", vertical="center")

    for assignee in sorted(by_assignee.keys()):
        sheet = wb.create_sheet(title=assignee[:31])
        sheet.append(WORKBOOK_HEADERS)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center
        for seq, w in enumerate(by_assignee[assignee], start=1):
            record_text = "\n".join(r["content"] for r in w["records"]) if w["records"] else ""
            record_time = "\n".join(r["recorded_at"] for r in w["records"]) if w["records"] else ""
            sheet.append(
                [
                    seq,
                    w["work_id"],
                    w["assignee"],
                    w["work_item"],
                    w["work_content"],
                    w["frequency"],
                    record_text,
                    record_time,
                    "是" if w["closed"] else "否",
                ]
            )
        widths = [6, 14, 10, 22, 32, 12, 36, 18, 8]
        for col, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = wrap
            row[0].alignment = center
            row[1].alignment = center
            row[8].alignment = center
        sheet.freeze_panes = "A2"

    path = workbook_path()
    wb.save(path)
    logger.info("recurring workbook rebuilt: %s sheets=%s", path, len(by_assignee))
    return path


def workbook_file_path() -> str:
    path = workbook_path()
    if not os.path.exists(path):
        rebuild_workbook()
    return path


def workbook_sheets() -> list[str]:
    from openpyxl import load_workbook

    path = workbook_file_path()
    wb = load_workbook(path, read_only=True)
    names = list(wb.sheetnames)
    wb.close()
    return names
