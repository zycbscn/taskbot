import io
import os
from datetime import date, datetime, timedelta

from PIL import Image, ImageDraw, ImageFont

from bot.custom_fields import field_labels, field_value
from bot.service import _collect_report

SCALE = 2
W = 960 * SCALE
PAD = 36 * SCALE

C_TITLE_BG = (31, 45, 61)
C_WHITE = (255, 255, 255)
C_BG = (255, 255, 255)
C_TEXT = (48, 49, 51)
C_SUB = (144, 147, 153)
C_BORDER = (235, 238, 245)
C_HEAD_BG = (245, 247, 250)
C_ZEBRA = (250, 251, 252)
C_RED = (245, 108, 108)
C_ORANGE = (230, 162, 60)
C_GREEN = (103, 194, 58)
C_BLUE = (64, 158, 255)
C_BAR_BG = (235, 238, 245)
C_NEW_TASK = (217, 131, 0)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    size = size * SCALE
    candidates = (
        ["msyhbd.ttc", "msyh.ttc", "simhei.ttf"]
        if bold
        else ["msyh.ttc", "msyhbd.ttc", "simhei.ttf"]
    )
    for name in candidates:
        path = os.path.join(r"C:\Windows\Fonts", name)
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    for path in ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _text_w(font, text: str) -> float:
    return font.getlength(text)


def _truncate(font, text: str, max_w: float) -> str:
    if _text_w(font, text) <= max_w:
        return text
    while text and _text_w(font, text + "…") > max_w:
        text = text[:-1]
    return text + "…"


def _wrap_text(font, text: str, max_w: float) -> list[str]:
    if not text:
        return ["—"]
    # 先按换行符分割，保留时间分隔
    paragraphs = text.split("\n")
    all_lines = []
    for para in paragraphs:
        if not para:
            continue
        # 对每段按宽度自动换行
        if _text_w(font, para) <= max_w:
            all_lines.append(para)
        else:
            current = ""
            for ch in para:
                test = current + ch
                if _text_w(font, test) > max_w:
                    if current:
                        all_lines.append(current)
                    current = ch
                else:
                    current = test
            if current:
                all_lines.append(current)
    return all_lines if all_lines else ["—"]


def _rounded_rect(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius * SCALE, fill=fill)


def build_report_image(kind: str = "report", assignee: str | None = None) -> tuple[bytes, str]:
    d = _collect_report(assignee)
    today = d["today"]
    pending_n = len(d["pending"])
    done_n = len(d["done_recent"])

    f_title = _font(25, bold=True)
    f_h = _font(17, bold=True)
    f_body = _font(15)
    f_small = _font(14)

    from bot.settings import get_settings

    settings = get_settings()
    columns = settings["report_columns"]
    labels = field_labels()
    progress_counts = d.get("progress_counts", {})

    if kind == "remind":
        sections = {"overdue", "due_today"}
        title = "逾期与今日到期任务提醒"
        summary = f"逾期 {len(d['overdue'])} 项 · 今日到期 {len(d['due_today'])} 项"
        footer = "请尽快推进，回复「进展 ＜编号＞ ＜内容＞」可反馈推进情况"
        filename = f"任务提醒_{today.strftime('%Y%m%d')}.png"
    else:
        sections = set(settings["report_sections"])
        title = "任务完成情况通报" if not assignee else f"{assignee} 的任务"
        summary = f"未完成 {pending_n} 项 · 近24小时完成 {done_n} 项 · 逾期 {len(d['overdue'])} 项"
        if assignee:
            summary = f"责任人：{assignee} · " + summary
        footer = '回复「进展 ＜编号＞ ＜内容＞」可反馈推进情况'
        filename = (
            f"任务通报_{today.strftime('%Y%m%d')}.png"
            if not assignee
            else f"{assignee}_任务_{today.strftime('%Y%m%d')}.png"
        )

    rows = []
    if "overdue" in sections:
        rows += [(t, "❗ 逾期", C_RED) for t in d["overdue"]]
    if "due_today" in sections:
        rows += [(t, "今日到期", C_ORANGE) for t in d["due_today"]]
    if "upcoming" in sections:
        rows += [(t, "未完成", C_BLUE) for t in d["upcoming"]]
    if "no_due" in sections:
        rows += [(t, "未完成", C_BLUE) for t in d["no_due"]]
    rows.sort(key=lambda r: (r[0].display_no or 999999, r[0].id))

    done_rows = []
    if "done_recent" in sections:
        done_rows = [(t, "✅ 完成", C_GREEN) for t in d["done_recent"]]
        done_rows.sort(key=lambda r: (r[0].display_no or 999999, r[0].id))

    base_row_h = 36 * SCALE
    line_h = 20 * SCALE
    cell_pad = 8 * SCALE
    table_head_h = 34 * SCALE
    title_h = 56 * SCALE
    summary_h = 32 * SCALE
    footer_h = 32 * SCALE

    col_defs = [(key, labels.get(key, key)) for key in columns]
    col_widths = settings.get("column_widths", {})
    
    # 使用绝对像素宽度：权重值 × BASE_UNIT 作为列宽
    # 目标总宽度约 3000px
    BASE_UNIT = 86 * SCALE
    col_ws = [col_widths.get(k, 1.0) * BASE_UNIT for k, _ in col_defs]
    
    # 动态计算表格宽度和图片宽度
    table_w = sum(col_ws)
    img_w = int(table_w + PAD * 2)

    wrap_keys = {"title", "detail", "source"}
    for key, _ in col_defs:
        if key not in ("id", "status", "due_date", "created_at", "updated_at", "done_at", "progress_count", "source"):
            wrap_keys.add(key)
    
    # 定义需要居中对齐的列
    center_keys = {"source", "cf_1", "id", "task_code", "created_at", "due_date", "status"}

    now = datetime.now()
    one_day_ago = now - timedelta(hours=24)

    row_data = []
    for t, status_txt, color in rows:
        is_new = t.created_at and t.created_at >= one_day_ago
        cells = []
        max_lines = 1
        for i, (key, _) in enumerate(col_defs):
            if key == "status":
                cell_text = status_txt
                cell_color = color
            else:
                cell_text = field_value(t, key, progress_counts.get(t.id, 0)) or "—"
                if key == "created_at" and t.created_at:
                    cell_text = t.created_at.strftime("%m-%d")
                elif key == "due_date" and t.due_date:
                    cell_text = t.due_date.strftime("%m-%d")
                cell_color = C_NEW_TASK if is_new else C_TEXT
            max_cell_w = col_ws[i] - cell_pad * 2
            if key in wrap_keys:
                lines = _wrap_text(f_small, cell_text, max_cell_w)
            else:
                lines = [_truncate(f_small, cell_text, max_cell_w)]
            max_lines = max(max_lines, len(lines))
            cells.append((lines, cell_color))
        row_h = max(base_row_h, cell_pad * 2 + max_lines * line_h)
        row_data.append((cells, row_h, color))

    done_row_data = []
    for t, status_txt, color in done_rows:
        is_new = t.created_at and t.created_at >= one_day_ago
        cells = []
        max_lines = 1
        for i, (key, _) in enumerate(col_defs):
            if key == "status":
                cell_text = status_txt
                cell_color = color
            else:
                cell_text = field_value(t, key, progress_counts.get(t.id, 0)) or "—"
                if key == "created_at" and t.created_at:
                    cell_text = t.created_at.strftime("%m-%d")
                elif key == "due_date" and t.due_date:
                    cell_text = t.due_date.strftime("%m-%d")
                cell_color = C_NEW_TASK if is_new else C_TEXT
            max_cell_w = col_ws[i] - cell_pad * 2
            if key in wrap_keys:
                lines = _wrap_text(f_small, cell_text, max_cell_w)
            else:
                lines = [_truncate(f_small, cell_text, max_cell_w)]
            max_lines = max(max_lines, len(lines))
            cells.append((lines, cell_color))
        row_h = max(base_row_h, cell_pad * 2 + max_lines * line_h)
        done_row_data.append((cells, row_h, color))

    total_row_h = sum(rh for _, rh, _ in row_data) if row_data else base_row_h
    done_section_h = 0
    if done_row_data:
        done_section_h = (
            20 * SCALE
            + 24 * SCALE
            + table_head_h
            + sum(rh for _, rh, _ in done_row_data)
        )
    height = (
        PAD
        + title_h
        + 16 * SCALE
        + summary_h
        + 16 * SCALE
        + table_head_h
        + total_row_h
        + done_section_h
        + 30 * SCALE
        + footer_h
        + PAD
    )

    img = Image.new("RGB", (img_w, height), C_BG)
    draw = ImageDraw.Draw(img)

    y = PAD
    _rounded_rect(draw, (PAD, y, img_w - PAD, y + title_h), 12, C_TITLE_BG)
    title_w = _text_w(f_title, title)
    title_x = (img_w - title_w) / 2
    draw.text((title_x, y + (title_h - _text_w(f_title, "测")) / 2), title, font=f_title, fill=C_WHITE)
    date_txt = today.strftime("%Y-%m-%d")
    draw.text(
        (img_w - PAD - 24 * SCALE - _text_w(f_body, date_txt), y + (title_h - _text_w(f_body, "测")) / 2),
        date_txt,
        font=f_body,
        fill=(200, 210, 225),
    )
    y += title_h + 16 * SCALE

    draw.text((PAD, y + 2 * SCALE), summary, font=f_h, fill=C_TEXT)
    y += summary_h + 16 * SCALE

    x = PAD
    draw.rectangle((PAD, y, img_w - PAD, y + table_head_h), fill=C_HEAD_BG)
    for i, (_, label) in enumerate(col_defs):
        label_text = _truncate(f_body, label, col_ws[i] - cell_pad * 2)
        label_w = _text_w(f_body, label_text)
        label_x = x + (col_ws[i] - label_w) / 2
        draw.text(
            (label_x, y + 8 * SCALE),
            label_text,
            font=f_body,
            fill=C_SUB,
        )
        x += col_ws[i]
    y += table_head_h

    if not row_data:
        empty_txt = "暂无逾期或今日到期任务" if kind == "remind" else "暂无未完成任务"
        draw.text((PAD + cell_pad, y + 8 * SCALE), empty_txt, font=f_body, fill=C_SUB)
        y += base_row_h
    else:
        for ri, (cells, row_h, color) in enumerate(row_data):
            if ri % 2 == 1:
                draw.rectangle((PAD, y, img_w - PAD, y + row_h), fill=C_ZEBRA)
            x = PAD
            for i, (lines, cell_color) in enumerate(cells):
                text_y = y + (row_h - len(lines) * line_h) / 2
                key = col_defs[i][0]
                for li, line in enumerate(lines):
                    if key in center_keys:
                        # 居中对齐
                        text_w = _text_w(f_small, line)
                        text_x = x + (col_ws[i] - text_w) / 2
                    else:
                        # 左对齐
                        text_x = x + cell_pad
                    draw.text(
                        (text_x, text_y + li * line_h),
                        line,
                        font=f_small,
                        fill=cell_color,
                    )
                x += col_ws[i]
            y += row_h

    if done_row_data:
        y += 20 * SCALE
        draw.text((PAD, y + 2 * SCALE), f"✅ 近 24 小时已完成（{len(done_row_data)}）", font=f_h, fill=C_GREEN)
        y += 24 * SCALE + 16 * SCALE

        x = PAD
        draw.rectangle((PAD, y, img_w - PAD, y + table_head_h), fill=C_HEAD_BG)
        for i, (_, label) in enumerate(col_defs):
            label_text = _truncate(f_body, label, col_ws[i] - cell_pad * 2)
            label_w = _text_w(f_body, label_text)
            label_x = x + (col_ws[i] - label_w) / 2
            draw.text(
                (label_x, y + 8 * SCALE),
                label_text,
                font=f_body,
                fill=C_SUB,
            )
            x += col_ws[i]
        y += table_head_h

        for ri, (cells, row_h, color) in enumerate(done_row_data):
            if ri % 2 == 1:
                draw.rectangle((PAD, y, img_w - PAD, y + row_h), fill=C_ZEBRA)
            x = PAD
            for i, (lines, cell_color) in enumerate(cells):
                text_y = y + (row_h - len(lines) * line_h) / 2
                key = col_defs[i][0]
                for li, line in enumerate(lines):
                    if key in center_keys:
                        # 居中对齐
                        text_w = _text_w(f_small, line)
                        text_x = x + (col_ws[i] - text_w) / 2
                    else:
                        # 左对齐
                        text_x = x + cell_pad
                    draw.text(
                        (text_x, text_y + li * line_h),
                        line,
                        font=f_small,
                        fill=cell_color,
                    )
                x += col_ws[i]
            y += row_h

    draw.line((PAD, y + 6 * SCALE, img_w - PAD, y + 6 * SCALE), fill=C_BORDER, width=SCALE)
    draw.text(
        (PAD, y + 14 * SCALE),
        footer,
        font=f_small,
        fill=C_SUB,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), filename


def build_statistics_image(month: str | None = None) -> tuple[bytes, str]:
    from bot.statistics import build_statistics_by_assignee

    stats = build_statistics_by_assignee(month=month)
    today = stats["date"]

    f_title = _font(25, bold=True)
    f_h = _font(17, bold=True)
    f_body = _font(15)
    f_small = _font(14)

    if month:
        title = f"任务统计报表（{month}）"
        filename = f"统计报表_{month}_{date.today().strftime('%Y%m%d')}.png"
    else:
        title = "任务统计报表"
        filename = f"统计报表_{date.today().strftime('%Y%m%d')}.png"
    footer = "按责任人统计任务下达数、完成数、进行中数、逾期完成数、已关闭数"

    headers = ["责任人", "下达数", "完成数", "进行中", "逾期完成", "已关闭"]
    rows = []
    for row in stats["rows"]:
        rows.append([
            row["assignee"],
            str(row["total"]),
            str(row["done"]),
            str(row["pending"]),
            str(row["completed_late"]),
            str(row["cancelled"]),
        ])

    summary = stats["summary"]
    summary_row = [
        summary["assignee"],
        str(summary["total"]),
        str(summary["done"]),
        str(summary["pending"]),
        str(summary["completed_late"]),
        str(summary["cancelled"]),
    ]

    base_row_h = 36 * SCALE
    line_h = 20 * SCALE
    cell_pad = 8 * SCALE
    table_head_h = 34 * SCALE
    title_h = 56 * SCALE
    summary_h = 32 * SCALE
    footer_h = 32 * SCALE

    col_ws = [(W - PAD * 2) / len(headers)] * len(headers)

    row_data = []
    for row in rows:
        cells = []
        max_lines = 1
        for i, cell_text in enumerate(row):
            max_cell_w = col_ws[i] - cell_pad * 2
            lines = [_truncate(f_small, cell_text, max_cell_w)]
            max_lines = max(max_lines, len(lines))
            cells.append((lines, C_TEXT))
        row_h = max(base_row_h, cell_pad * 2 + max_lines * line_h)
        row_data.append((cells, row_h))

    summary_cells = []
    for cell_text in summary_row:
        lines = [_truncate(f_small, cell_text, col_ws[0] - cell_pad * 2)]
        summary_cells.append((lines, C_TEXT))
    summary_row_h = max(base_row_h, cell_pad * 2 + line_h)

    total_row_h = sum(rh for _, rh in row_data) if row_data else base_row_h
    height = (
        PAD
        + title_h
        + 16 * SCALE
        + summary_h
        + 16 * SCALE
        + table_head_h
        + total_row_h
        + 16 * SCALE
        + summary_row_h
        + 30 * SCALE
        + footer_h
        + PAD
    )

    img = Image.new("RGB", (W, height), C_BG)
    draw = ImageDraw.Draw(img)

    y = PAD
    _rounded_rect(draw, (PAD, y, W - PAD, y + title_h), 12, C_TITLE_BG)
    title_w = _text_w(f_title, title)
    title_x = (W - title_w) / 2
    draw.text((title_x, y + (title_h - _text_w(f_title, "测")) / 2), title, font=f_title, fill=C_WHITE)
    draw.text(
        (W - PAD - 24 * SCALE - _text_w(f_body, today), y + (title_h - _text_w(f_body, "测")) / 2),
        today,
        font=f_body,
        fill=(200, 210, 225),
    )
    y += title_h + 16 * SCALE

    summary_text = f"共 {len(stats['rows'])} 位责任人 · 总任务 {summary['total']} 项"
    draw.text((PAD, y + 2 * SCALE), summary_text, font=f_h, fill=C_TEXT)
    y += summary_h + 16 * SCALE

    x = PAD
    draw.rectangle((PAD, y, W - PAD, y + table_head_h), fill=C_HEAD_BG)
    for i, header in enumerate(headers):
        header_text = _truncate(f_body, header, col_ws[i] - cell_pad * 2)
        header_w = _text_w(f_body, header_text)
        header_x = x + (col_ws[i] - header_w) / 2
        draw.text(
            (header_x, y + 8 * SCALE),
            header_text,
            font=f_body,
            fill=C_SUB,
        )
        x += col_ws[i]
    y += table_head_h

    if not row_data:
        draw.text((PAD + cell_pad, y + 8 * SCALE), "暂无统计数据", font=f_body, fill=C_SUB)
        y += base_row_h
    else:
        for ri, (cells, row_h) in enumerate(row_data):
            if ri % 2 == 1:
                draw.rectangle((PAD, y, W - PAD, y + row_h), fill=C_ZEBRA)
            x = PAD
            for i, (lines, cell_color) in enumerate(cells):
                text_y = y + (row_h - len(lines) * line_h) / 2
                for li, line in enumerate(lines):
                    color = C_RED if i == 4 and line != "0" else cell_color
                    line_w = _text_w(f_small, line)
                    draw.text(
                        (x + (col_ws[i] - line_w) / 2, text_y + li * line_h),
                        line,
                        font=f_small,
                        fill=color,
                    )
                x += col_ws[i]
            y += row_h

    y += 16 * SCALE
    draw.rectangle((PAD, y, W - PAD, y + summary_row_h), fill=(240, 249, 235))
    x = PAD
    for i, (lines, cell_color) in enumerate(summary_cells):
        text_y = y + (summary_row_h - len(lines) * line_h) / 2
        for li, line in enumerate(lines):
            line_w = _text_w(f_small, line)
            draw.text(
                (x + (col_ws[i] - line_w) / 2, text_y + li * line_h),
                line,
                font=f_small,
                fill=C_TEXT,
            )
        x += col_ws[i]
    y += summary_row_h

    draw.line((PAD, y + 6 * SCALE, W - PAD, y + 6 * SCALE), fill=C_BORDER, width=SCALE)
    draw.text(
        (PAD, y + 14 * SCALE),
        footer,
        font=f_small,
        fill=C_SUB,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), filename
