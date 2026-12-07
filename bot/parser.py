import re
from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKDAY_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}


@dataclass
class Command:
    action: str
    task_id: int | None = None
    task_ids: list[int] = field(default_factory=list)
    text: str = ""
    due_date: date | None = None
    source: str = ""
    supp_field: str = ""
    extra: dict = field(default_factory=dict)
    raw: str = field(default="", repr=False)


def _alt(words) -> str:
    return "|".join(re.escape(w) for w in words)


def _extract_due_date(text: str, today: date) -> tuple[str, date | None]:
    original = text

    iso = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日号]?", text)
    if iso:
        try:
            d = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            return _remove_span(text, iso.span()), d
        except ValueError:
            pass

    md = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?", text)
    if md:
        try:
            month, day = int(md.group(1)), int(md.group(2))
            d = date(today.year, month, day)
            if d < today:
                d = date(today.year + 1, month, day)
            return _remove_span(text, md.span()), d
        except ValueError:
            pass

    rel = re.search(r"(今天|今日|明天|明日|后天|大后天)", text)
    if rel:
        word = rel.group(1)
        offset = {"今天": 0, "今日": 0, "明天": 1, "明日": 1, "后天": 2, "大后天": 3}[word]
        return _remove_span(text, rel.span()), today + timedelta(days=offset)

    n_days = re.search(r"(\d+)\s*天后", text)
    if n_days:
        return _remove_span(text, n_days.span()), today + timedelta(days=int(n_days.group(1)))

    n_weeks = re.search(r"(\d+)\s*(?:周|个星期|星期)后", text)
    if n_weeks:
        return _remove_span(text, n_weeks.span()), today + timedelta(weeks=int(n_weeks.group(1)))

    next_week = re.search(r"下(?:周|个?星期)([一二三四五六日天])", text)
    if next_week:
        target = WEEKDAY_MAP[next_week.group(1)]
        days_ahead = (target - today.weekday()) % 7 + 7
        return _remove_span(text, next_week.span()), today + timedelta(days=days_ahead)

    this_week = re.search(r"(?:周|星期)([一二三四五六日天])", text)
    if this_week:
        target = WEEKDAY_MAP[this_week.group(1)]
        days_ahead = (target - today.weekday()) % 7
        return _remove_span(text, this_week.span()), today + timedelta(days=days_ahead)

    return original, None


def _remove_span(text: str, span: tuple[int, int]) -> str:
    cleaned = text[: span[0]] + text[span[1] :]
    cleaned = re.sub(r"(截止|截至|到|deadline|due)\s*[:：]?\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,，。:：-—")
    return cleaned


def _extract_task_id(text: str) -> tuple[int | None, str]:
    m = re.match(r"^\s*#?\s*(\d+)\s*[:：]?\s*(.*)$", text, re.DOTALL)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None, text.strip()


def _extract_task_ids(text: str) -> list[int]:
    """提取多个任务 ID，支持逗号、顿号、空格分隔"""
    # 匹配 #1 或 1 格式，支持多种分隔符
    ids = re.findall(r"#?\s*(\d+)", text)
    return [int(i) for i in ids]


def _field_label_map() -> dict[str, str]:
    from bot.custom_fields import label_to_key

    return label_to_key()


def _settable_label_map() -> dict[str, str]:
    from bot.custom_fields import is_settable

    return {label: key for label, key in _field_label_map().items() if is_settable(key)}


def _parse_structured(text: str) -> dict:
    label_map = _settable_label_map()
    matches = []
    for label, key in label_map.items():
        for m in re.finditer(re.escape(label) + r"\s*[:：]", text):
            matches.append((m.start(), m.end(), key))
    matches.sort()

    dedup = []
    for start, end, key in matches:
        if dedup and start < dedup[-1][1]:
            continue
        dedup.append((start, end, key))

    fields: dict[str, str] = {}
    for i, (start, end, key) in enumerate(dedup):
        seg_end = dedup[i + 1][0] if i + 1 < len(dedup) else len(text)
        value = text[end:seg_end].strip(" \t\r\n,，;；、。　")
        if value:
            fields[key] = value
    return fields


def _has_structured_field(text: str) -> bool:
    return any(
        re.search(re.escape(label) + r"\s*[:：]", text) for label in _settable_label_map()
    )


def parse(text: str, today: date | None = None) -> Command:
    from bot.commands import EXACT_ACTIONS, get_keywords

    kw = get_keywords()
    today = today or date.today()
    raw = text
    stripped = text.strip()
    lowered = stripped.lower()

    for action in EXACT_ACTIONS:
        if lowered in {w.lower() for w in kw[action]}:
            return Command(action, raw=raw)

    done = re.match(
        rf"^(?:{_alt(kw['done'])})\s*(.+)$", stripped, re.IGNORECASE | re.DOTALL
    )
    if done:
        ids = _extract_task_ids(done.group(1))
        if ids:
            return Command("done", task_id=ids[0], task_ids=ids, raw=raw)

    cancel = re.match(
        rf"^(?:{_alt(kw['cancel'])})\s*(.+)$", stripped, re.IGNORECASE | re.DOTALL
    )
    if cancel:
        ids = _extract_task_ids(cancel.group(1))
        if ids:
            return Command("cancel", task_id=ids[0], task_ids=ids, raw=raw)

    detail = re.match(rf"^(?:{_alt(kw['detail'])})\s*#?\s*(\d+)\s*$", stripped, re.IGNORECASE)
    if detail:
        return Command("detail", task_id=int(detail.group(1)), raw=raw)

    progress = re.match(
        rf"^(?:{_alt(kw['progress'])})\s*#?\s*(\d+)\s*[:：]?\s*(.*)$",
        stripped,
        re.IGNORECASE | re.DOTALL,
    )
    if progress:
        return Command(
            "progress", task_id=int(progress.group(1)), text=progress.group(2).strip(), raw=raw
        )

    supp_labels = _settable_label_map()
    if supp_labels:
        supp_alternatives = "|".join(re.escape(label) for label in supp_labels)
        supplement = re.match(
            rf"^(?:{_alt(kw['supplement'])})\s*#?\s*(\d+)\s*[:：]?\s*({supp_alternatives})\s*[:：]?\s*(.*)$",
            stripped,
            re.DOTALL,
        )
        if supplement:
            task_id = int(supplement.group(1))
            key = supp_labels[supplement.group(2)]
            value = supplement.group(3).strip()
            if key == "due_date":
                _, due = _extract_due_date(value, today)
                return Command(
                    "supplement", task_id=task_id, due_date=due, supp_field=key, raw=raw
                )
            return Command("supplement", task_id=task_id, text=value, supp_field=key, raw=raw)

    if _has_structured_field(stripped):
        fields = _parse_structured(stripped)
        if fields:
            return Command("add_structured", extra=fields, raw=raw)

    # 必须以"添加"、"新增"等关键词开头才记录为任务
    add_prefix = re.match(rf"^(?:{_alt(kw['add'])})\s*[:：]?\s*(.+)$", stripped, re.DOTALL)
    if not add_prefix:
        # 没有前缀，不记录为任务，返回帮助信息
        return Command("help", raw=raw)

    body = add_prefix.group(1).strip()
    if not body:
        return Command("help", raw=raw)

    clean_title, due = _extract_due_date(body, today)
    if not clean_title:
        clean_title = body
    return Command("add", text=clean_title, due_date=due, raw=raw)
