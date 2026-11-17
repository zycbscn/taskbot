import json

from database import SessionLocal
from models import Setting

KEY = "command_keywords"

COMMAND_LABELS = {
    "help": "帮助",
    "list": "未完成列表",
    "all": "全部任务",
    "report": "情况通报",
    "stats": "统计报表",
    "export": "下载明细",
    "done": "完成任务",
    "cancel": "取消任务",
    "detail": "任务详情",
    "progress": "进展反馈",
    "supplement": "补全字段",
    "add": "快捷新增前缀",
}

DEFAULT_KEYWORDS = {
    "help": ["帮助", "help", "?", "？"],
    "list": ["列表", "待办", "未完成", "list", "todo"],
    "all": ["全部", "所有", "all"],
    "report": ["报告", "通报", "汇报", "发通报", "report"],
    "stats": ["统计", "统计报表", "报表", "统计图", "stats", "statistics", "发送统计报表", "发统计", "统计报告"],
    "export": ["下载明细", "明细", "导出", "导出明细", "表格", "export", "download"],
    "done": ["完成", "做完", "搞定", "done"],
    "cancel": ["取消", "删除", "关闭", "cancel", "del"],
    "detail": ["详情", "详细", "detail"],
    "progress": ["进展", "进度", "反馈", "推进", "update"],
    "supplement": ["补充", "补全", "完善"],
    "add": ["添加", "新增", "新建", "加个", "记一下", "任务", "add"],
}

EXACT_ACTIONS = ("help", "list", "all", "report", "stats", "export")


def get_keywords() -> dict:
    result = {k: list(v) for k, v in DEFAULT_KEYWORDS.items()}
    with SessionLocal() as session:
        row = session.get(Setting, KEY)
        if row and row.value:
            try:
                saved = json.loads(row.value)
            except (ValueError, TypeError):
                saved = {}
            for k in DEFAULT_KEYWORDS:
                if isinstance(saved.get(k), list):
                    words = [str(w).strip() for w in saved[k] if str(w).strip()]
                    if words:
                        result[k] = words
    return result


def save_keywords(data: dict) -> dict:
    cleaned = {}
    for k in DEFAULT_KEYWORDS:
        words = [str(w).strip() for w in data.get(k, []) if str(w).strip()]
        if not words:
            raise ValueError(f"「{COMMAND_LABELS[k]}」的指令词不能为空")
        cleaned[k] = words[:20]

    seen: dict[str, str] = {}
    for k, words in cleaned.items():
        for w in words:
            if w.lower() in seen:
                raise ValueError(
                    f"指令词「{w}」同时出现在「{COMMAND_LABELS[seen[w.lower()]]}」和「{COMMAND_LABELS[k]}」中，会冲突"
                )
            seen[w.lower()] = k

    with SessionLocal() as session:
        row = session.get(Setting, KEY)
        value = json.dumps(cleaned, ensure_ascii=False)
        if row is None:
            session.add(Setting(key=KEY, value=value))
        else:
            row.value = value
        session.commit()
    return cleaned
