from pathlib import Path
import hashlib
import hmac
import logging
import time
import json as _json
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware import Middleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
import httpx


class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.endswith(".html"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response


class TeamMiddleware:
    """根据请求的 ?team= 参数设置团队上下文。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            from bot.context import set_team
            from bot.teams import get_team_id_by_code

            query = parse_qs(
                (scope.get("query_string") or b"").decode("utf-8", errors="replace")
            )
            code = (query.get("team") or [""])[0].strip()
            set_team(get_team_id_by_code(code) if code else 1)
        await self.app(scope, receive, send)


import config
import feishu_app
from bot import build_report_text
from bot.service import build_report_table_data
from bot.commands import COMMAND_LABELS, get_keywords, save_keywords
from bot.custom_fields import (
    create_field,
    delete_field,
    field_value,
    list_fields,
    reorder_fields,
    update_field,
)
from bot.dispatch import push_report
from bot.settings import (
    REPORT_SECTIONS,
    get_settings,
    save_settings,
)
from scheduler import reload_scheduler
from database import SessionLocal
from models import STATUS_CANCELLED, STATUS_DONE, STATUS_PENDING, Task, TaskLog

app = FastAPI(title="任务机器人管理后台")
app.add_middleware(NoCacheMiddleware)
app.add_middleware(TeamMiddleware)


def _team_id() -> int:
    from bot.context import get_team

    return get_team()



# --- 小程序认证 ---

def _make_token(openid: str) -> str:
    """生成简易 Token: openid.timestamp.hmac_signature"""
    ts = str(int(time.time()))
    sig = hmac.new(
        config.WX_MINI_TOKEN_SECRET.encode(),
        f"{openid}.{ts}".encode(),
        hashlib.sha256,
    ).hexdigest()[:16]
    return f"{openid}.{ts}.{sig}"


def _verify_token(token: str) -> str | None:
    """验证 Token，返回 openid 或 None"""
    if not token:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    openid, ts, sig = parts
    # Token 有效期 30 天
    if time.time() - int(ts) > 30 * 24 * 3600:
        return None
    expected = hmac.new(
        config.WX_MINI_TOKEN_SECRET.encode(),
        f"{openid}.{ts}".encode(),
        hashlib.sha256,
    ).hexdigest()[:16]
    if sig != expected:
        return None
    return openid


def _get_mini_user(request: Request) -> str:
    """从请求头获取小程序用户 openid"""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:]
    else:
        token = request.query_params.get("token", "")
    openid = _verify_token(token)
    if not openid:
        raise HTTPException(401, "未登录或登录已过期")
    return openid


class SettingsBody(BaseModel):
    list_columns: list[str]
    report_sections: list[str]
    report_columns: list[str]
    report_schedules: list[dict]
    reminder_schedules: list[dict]
    statistics_schedules: list[dict] = []
    column_widths: dict[str, float] = {}


class FieldBody(BaseModel):
    label: str
    required: bool = False


class FieldUpdateBody(BaseModel):
    label: str | None = None
    required: bool | None = None


@app.get("/api/teams")
def list_teams_api():
    from bot.teams import list_teams

    return {"teams": list_teams()}


@app.post("/api/teams")
def create_team_api(body: dict):
    from bot.teams import create_team

    try:
        return create_team(
            body.get("code", ""), body.get("name", ""), body.get("approver", "")
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/teams/{team_id}")
def update_team_api(team_id: int, body: dict):
    from bot.teams import update_team

    try:
        return update_team(
            team_id,
            name=body.get("name"),
            approver=body.get("approver"),
            enabled=body.get("enabled"),
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/meta")
def meta():
    return {
        "task_fields": {f["key"]: f["label"] for f in list_fields()},
        "report_sections": REPORT_SECTIONS,
    }


@app.get("/api/fields")
def fields():
    return list_fields()


@app.post("/api/fields")
def add_field(body: FieldBody):
    try:
        return create_field(body.label, body.required)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/fields/reorder")
def reorder_field_order(body: dict):
    keys = body.get("keys", [])
    if not isinstance(keys, list):
        raise HTTPException(400, "keys 必须是列表")
    return reorder_fields(keys)


@app.put("/api/fields/{key}")
def edit_field(key: str, body: FieldUpdateBody):
    try:
        return update_field(key, body.label, body.required)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/fields/{key}")
def remove_field(key: str):
    try:
        delete_field(key)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/keywords")
def read_keywords():
    return {"labels": COMMAND_LABELS, "keywords": get_keywords()}


@app.put("/api/keywords")
def update_keywords(body: dict):
    try:
        return {"keywords": save_keywords(body)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/settings")
def read_settings():
    return get_settings()


@app.put("/api/settings")
def update_settings(body: SettingsBody):
    result = save_settings(body.model_dump())
    reload_scheduler()
    return result


def _task_dict(t: Task, progress_count: int) -> dict:
    result = {f["key"]: field_value(t, f["key"], progress_count) for f in list_fields()}
    result["_id"] = t.id
    return result


@app.get("/api/tasks")
def list_tasks(status: str = "all"):
    with SessionLocal() as session:
        stmt = select(Task).where(Task.team_id == _team_id()).order_by(Task.display_no, Task.id)
        if status in (STATUS_PENDING, STATUS_DONE, STATUS_CANCELLED):
            stmt = stmt.where(Task.status == status)
        tasks = list(session.scalars(stmt))
        counts = dict(
            session.execute(
                select(TaskLog.task_id, func.count(TaskLog.id))
                .where(TaskLog.action == "progress")
                .group_by(TaskLog.task_id)
            ).all()
        )
    return [_task_dict(t, counts.get(t.id, 0)) for t in tasks]


def _set_status(task_id: int, status: str) -> dict:
    from bot.service import renumber_all

    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        task.status = status
        if status == STATUS_DONE:
            from datetime import datetime

            task.done_at = datetime.now()
            
            # 检查是否逾期完成
            if task.due_date and task.done_at.date() > task.due_date:
                overdue_days = (task.done_at.date() - task.due_date).days
                log_content = f"后台标记完成（逾期{overdue_days}天）"
            else:
                log_content = "后台标记完成"
            
            session.add(
                TaskLog(task_id=task.id, action="completed", content=log_content)
            )
        elif status == STATUS_CANCELLED:
            session.add(
                TaskLog(task_id=task.id, action="cancelled", content="后台关闭")
            )
        renumber_all(session)
        session.commit()
        count = len([l for l in task.logs if l.action == "progress"])
        return _task_dict(task, count)


@app.post("/api/tasks/{task_id}/done")
def mark_done(task_id: int):
    return _set_status(task_id, STATUS_DONE)


@app.post("/api/tasks/{task_id}/cancel")
def mark_cancelled(task_id: int):
    return _set_status(task_id, STATUS_CANCELLED)


@app.delete("/api/tasks/{task_id}")
def delete_task_api(task_id: int):
    from bot.service import delete_task, renumber_all

    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        session.delete(task)
        renumber_all(session)
        session.commit()
    return {"ok": True}


@app.put("/api/tasks/{task_id}")
def update_task(task_id: int, body: dict):
    from bot.service import update_task_field

    key = body.get("key")
    value = body.get("value", "")
    if not key:
        raise HTTPException(400, "缺少字段名")
    
    result = update_task_field(task_id, key, value)
    if "未找到" in result or "不可编辑" in result or "格式错误" in result:
        raise HTTPException(400, result)
    return {"ok": True, "message": result}


@app.post("/api/tasks")
def create_task(body: dict):
    import threading

    from bot.service import create_task_from_web

    try:
        result = create_task_from_web(body)
    except ValueError as e:
        raise HTTPException(400, str(e))

    from bot.context import get_team, set_team

    current_team = get_team()

    def _notify() -> None:
        try:
            set_team(current_team)
            from bot.new_task_notify import notify_new_task

            notify_new_task(result["id"])
        except Exception:
            logging.exception("new task notify failed")

    threading.Thread(target=_notify, daemon=True).start()
    return result


@app.get("/api/tasks/{task_id}/progress")
def list_progress(task_id: int):
    """获取任务的进展记录列表"""
    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        logs = [
            {
                "id": log.id,
                "content": log.content,
                "created_at": log.created_at.strftime("%Y-%m-%d %H:%M"),
            }
            for log in task.logs
            if log.action == "progress"
        ]
    return {"task_id": task_id, "progress": logs}


@app.post("/api/tasks/{task_id}/progress")
def add_progress(task_id: int, body: dict):
    """新增进展记录"""
    from bot.custom_fields import get_extra, set_extra

    content = body.get("content", "").strip()
    if not content:
        raise HTTPException(400, "进展内容不能为空")

    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        log = TaskLog(task_id=task.id, action="progress", content=content)
        session.add(log)

        from datetime import date as _date
        today = _date.today()
        date_prefix = f"{today.month}.{today.day}-"
        existing = get_extra(task).get("progress_log", "")
        new_entry = f"{date_prefix} {content}"
        updated = existing + "\n" + new_entry if existing else new_entry
        set_extra(task, "progress_log", updated)
        session.commit()
    return {"ok": True, "message": f"已添加进展：{new_entry}"}


@app.put("/api/tasks/{task_id}/progress/{log_id}")
def edit_progress(task_id: int, log_id: int, body: dict):
    """编辑进展记录"""
    from bot.custom_fields import get_extra, set_extra

    content = body.get("content", "").strip()
    if not content:
        raise HTTPException(400, "进展内容不能为空")

    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        log = session.get(TaskLog, log_id)
        if not log or log.task_id != task.id or log.action != "progress":
            raise HTTPException(404, "进展记录不存在")

        old_content = log.content
        log.content = content
        log.created_at = log.created_at

        extra = get_extra(task)
        progress_log = extra.get("progress_log", "")
        if progress_log:
            lines = progress_log.split("\n")
            for i, line in enumerate(lines):
                if old_content in line:
                    prefix = line.split(old_content)[0] if old_content in line else ""
                    lines[i] = prefix + content
                    break
            set_extra(task, "progress_log", "\n".join(lines))
        session.commit()
    return {"ok": True, "message": "已更新进展记录"}


@app.delete("/api/tasks/{task_id}/progress/{log_id}")
def delete_progress(task_id: int, log_id: int):
    """删除进展记录"""
    from bot.custom_fields import get_extra, set_extra

    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        log = session.get(TaskLog, log_id)
        if not log or log.task_id != task.id or log.action != "progress":
            raise HTTPException(404, "进展记录不存在")

        old_content = log.content
        session.delete(log)

        extra = get_extra(task)
        progress_log = extra.get("progress_log", "")
        if progress_log:
            lines = progress_log.split("\n")
            lines = [l for l in lines if old_content not in l]
            set_extra(task, "progress_log", "\n".join(lines))
        session.commit()
    return {"ok": True, "message": "已删除进展记录"}


@app.get("/api/report/preview")
def report_preview():
    return build_report_table_data()


@app.post("/api/report/send")
async def send_report():
    ok = await push_report()
    return {"ok": ok, "hint": "" if ok else "没有可用渠道或推送目标"}


@app.post("/api/statistics/send")
async def send_statistics():
    from bot.dispatch import push_statistics

    ok = await push_statistics()
    return {"ok": ok, "hint": "" if ok else "没有可用渠道或推送目标"}


@app.get("/api/report/image")
def report_image(kind: str = "report", month: str | None = None):
    """按飞书通报样式生成图片，供其他通道（企业微信）复用。"""
    from bot.report_image import build_report_image, build_statistics_image

    if kind == "statistics":
        data, filename = build_statistics_image(month=month)
    else:
        data, filename = build_report_image(kind)
    ascii_name = f"{'statistics' if kind == 'statistics' else kind}.png"
    return Response(
        content=data,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="{ascii_name}"'},
    )


@app.get("/api/assignee-aliases")
def read_assignee_aliases():
    from bot.aliases import get_aliases

    return {"aliases": get_aliases()}


@app.put("/api/assignee-aliases")
def update_assignee_aliases(body: dict):
    from bot.aliases import save_aliases

    return {"aliases": save_aliases(body.get("aliases") or {})}


@app.post("/api/refresh-groups")
def refresh_relay_groups():
    from bot.relay_bridge import list_relay_groups, refresh_directory
    from bot.relay_groups import get_group_ids

    sent = refresh_directory()
    time.sleep(5)
    return {
        "groups": list_relay_groups(),
        "selected": get_group_ids(),
        "refreshed": sent,
    }


@app.get("/api/relay-groups")
def read_relay_groups():
    from bot.relay_bridge import list_relay_groups
    from bot.relay_groups import get_group_ids

    return {"groups": list_relay_groups(), "selected": get_group_ids()}


@app.put("/api/relay-groups")
def update_relay_groups(body: dict):
    from bot.relay_groups import save_group_ids

    selected = save_group_ids(body.get("ids") or [])
    return {"selected": selected}


@app.get("/api/notify-channels")
def read_notify_channels():
    from bot.notify import get_all_channels

    return get_all_channels()


@app.put("/api/notify-channels")
def update_notify_channels(body: dict):
    from bot.notify import get_all_channels, save_category_channels, save_notify_channels

    try:
        category = str(body.get("category") or "").strip()
        channels = body.get("channels") or []
        if category:
            save_category_channels(category, channels)
        else:
            save_notify_channels(channels)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return get_all_channels()


@app.get("/api/statistics")
def get_statistics(month: str | None = None):
    from bot.statistics import build_statistics_by_assignee
    return build_statistics_by_assignee(month=month)


@app.post("/api/scheduler/pause")
def pause_scheduler_api():
    from scheduler import pause_scheduler, is_scheduler_paused
    pause_scheduler()
    return {"ok": True, "paused": is_scheduler_paused()}


@app.post("/api/scheduler/resume")
def resume_scheduler_api():
    from scheduler import resume_scheduler, is_scheduler_paused
    resume_scheduler()
    return {"ok": True, "paused": is_scheduler_paused()}


@app.get("/api/scheduler/status")
def scheduler_status_api():
    from scheduler import is_scheduler_paused, scheduler
    return {
        "running": scheduler.running,
        "paused": is_scheduler_paused(),
        "jobs": len(scheduler.get_jobs()) if scheduler.running else 0,
    }


# --- 小程序 API ---

class MiniLoginBody(BaseModel):
    code: str


@app.post("/api/mini/login")
async def mini_login(body: MiniLoginBody):
    """小程序登录：用 wx.login() 的 code 换取 token"""
    if not config.WX_MINI_APP_ID or not config.WX_MINI_APP_SECRET:
        raise HTTPException(503, "小程序未配置")

    url = "https://api.weixin.qq.com/sns/jscode2session"
    params = {
        "appid": config.WX_MINI_APP_ID,
        "secret": config.WX_MINI_APP_SECRET,
        "js_code": body.code,
        "grant_type": "authorization_code",
    }

    async with httpx.AsyncClient() as client:
        resp = await client.get(url, params=params, timeout=10)
        data = resp.json()

    if "openid" not in data:
        raise HTTPException(400, f"登录失败: {data.get('errmsg', '未知错误')}")

    openid = data["openid"]
    token = _make_token(openid)
    return {"token": token, "openid": openid}


@app.get("/api/mini/tasks")
def mini_list_tasks(status: str = "pending", openid: str = Depends(_get_mini_user)):
    """小程序：获取任务列表"""
    with SessionLocal() as session:
        stmt = select(Task).where(Task.team_id == _team_id()).order_by(Task.display_no, Task.id)
        if status in (STATUS_PENDING, STATUS_DONE, STATUS_CANCELLED):
            stmt = stmt.where(Task.status == status)
        tasks = list(session.scalars(stmt))
        counts = dict(
            session.execute(
                select(TaskLog.task_id, func.count(TaskLog.id))
                .where(TaskLog.action == "progress")
                .group_by(TaskLog.task_id)
            ).all()
        )
    return [_task_dict(t, counts.get(t.id, 0)) for t in tasks]


@app.post("/api/mini/tasks")
def mini_create_task(body: dict, openid: str = Depends(_get_mini_user)):
    """小程序：创建任务"""
    from bot.service import create_task_from_web
    try:
        return create_task_from_web(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/mini/tasks/{task_id}")
def mini_update_task(task_id: int, body: dict, openid: str = Depends(_get_mini_user)):
    """小程序：更新任务字段"""
    from bot.service import update_task_field
    key = body.get("key")
    value = body.get("value", "")
    if not key:
        raise HTTPException(400, "缺少字段名")
    result = update_task_field(task_id, key, value)
    if "未找到" in result or "不可编辑" in result or "格式错误" in result:
        raise HTTPException(400, result)
    return {"ok": True, "message": result}


@app.delete("/api/mini/tasks/{task_id}")
def mini_delete_task(task_id: int, openid: str = Depends(_get_mini_user)):
    """小程序：删除任务"""
    from bot.service import delete_task, renumber_all
    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is not None and task.team_id != _team_id():
            task = None
        if not task:
            raise HTTPException(404, "任务不存在")
        session.delete(task)
        renumber_all(session)
        session.commit()
    return {"ok": True}


@app.post("/api/mini/tasks/{task_id}/done")
def mini_mark_done(task_id: int, openid: str = Depends(_get_mini_user)):
    """小程序：完成任务"""
    return _set_status(task_id, STATUS_DONE)


@app.post("/api/mini/tasks/{task_id}/cancel")
def mini_mark_cancelled(task_id: int, openid: str = Depends(_get_mini_user)):
    """小程序：关闭任务"""
    return _set_status(task_id, STATUS_CANCELLED)


@app.get("/api/mini/fields")
def mini_list_fields(openid: str = Depends(_get_mini_user)):
    """小程序：获取字段列表"""
    return list_fields()


@app.get("/api/mini/statistics")
def mini_get_statistics(month: str | None = None, openid: str = Depends(_get_mini_user)):
    """小程序：获取统计数据"""
    from bot.statistics import build_statistics_by_assignee
    return build_statistics_by_assignee(month=month)


@app.get("/api/mini/report")
def mini_get_report(openid: str = Depends(_get_mini_user)):
    """小程序：获取通报预览数据"""
    return build_report_table_data()


# --- 企业微信 Webhook 配置 API ---

@app.get("/api/wecom/config")
def get_wecom_config():
    """获取企业微信 Webhook 配置"""
    return {
        "webhook_url": config.WECOM_WEBHOOK_URL or "",
        "enabled": bool(config.WECOM_WEBHOOK_URL),
    }


@app.put("/api/wecom/config")
def save_wecom_config(body: dict):
    """保存企业微信 Webhook 配置"""
    import os
    webhook_url = body.get("webhook_url", "").strip()

    # 更新 .env 文件
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()

        if "WECOM_WEBHOOK_URL=" in content:
            import re
            content = re.sub(
                r"WECOM_WEBHOOK_URL=.*",
                f"WECOM_WEBHOOK_URL={webhook_url}",
                content
            )
        else:
            content += f"\nWECOM_WEBHOOK_URL={webhook_url}\n"

        with open(env_path, "w", encoding="utf-8") as f:
            f.write(content)

        # 更新运行时配置
        config.WECOM_WEBHOOK_URL = webhook_url

        return {"ok": True, "webhook_url": webhook_url}
    except Exception as e:
        raise HTTPException(500, f"保存配置失败: {str(e)}")


@app.post("/api/wecom/test")
def test_wecom_webhook():
    """测试企业微信 Webhook"""
    from bot import wecom_webhook

    if not config.WECOM_WEBHOOK_URL:
        raise HTTPException(400, "未配置 Webhook URL")

    success = wecom_webhook.send_text(
        config.WECOM_WEBHOOK_URL,
        "✅ 任务机器人 Webhook 测试成功！"
    )

    if success:
        return {"ok": True, "message": "测试消息已发送"}
    else:
        raise HTTPException(500, "发送测试消息失败")


# --- 企业微信自建应用（个人消息）配置 API ---

@app.get("/api/wecom-app/config")
def get_wecom_app_config():
    """获取企业微信自建应用配置"""
    return {
        "corp_id": config.WECOM_CORP_ID or "",
        "agent_id": config.WECOM_AGENT_ID or "",
        "secret": config.WECOM_SECRET or "",
        "user_ids": config.WECOM_USER_IDS or "",
        "enabled": bool(config.WECOM_CORP_ID and config.WECOM_AGENT_ID and config.WECOM_SECRET and config.WECOM_USER_IDS),
    }


@app.put("/api/wecom-app/config")
def save_wecom_app_config(body: dict):
    """保存企业微信自建应用配置"""
    import os
    import re

    corp_id = body.get("corp_id", "").strip()
    agent_id = body.get("agent_id", "").strip()
    secret = body.get("secret", "").strip()
    user_ids = body.get("user_ids", "").strip()

    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()

        updates = {
            "WECOM_CORP_ID": corp_id,
            "WECOM_AGENT_ID": agent_id,
            "WECOM_SECRET": secret,
            "WECOM_USER_IDS": user_ids,
        }

        for key, value in updates.items():
            if f"{key}=" in content:
                content = re.sub(rf"{key}=.*", f"{key}={value}", content)
            else:
                content += f"\n{key}={value}\n"

        with open(env_path, "w", encoding="utf-8") as f:
            f.write(content)

        # 更新运行时配置
        config.WECOM_CORP_ID = corp_id
        config.WECOM_AGENT_ID = agent_id
        config.WECOM_SECRET = secret
        config.WECOM_USER_IDS = user_ids

        return {"ok": True}
    except Exception as e:
        raise HTTPException(500, f"保存配置失败: {str(e)}")


@app.get("/api/wecom-app/public-ip")
def get_public_ip():
    """获取当前公网IP（用于配置企业微信白名单）"""
    from bot import wecom_app as wecom_app_module
    ip = wecom_app_module.get_current_public_ip()
    return {"ip": ip}


@app.post("/api/wecom-app/test")
def test_wecom_app():
    """测试企业微信自建应用消息发送"""
    from bot import wecom_app as wecom_app_module

    if not wecom_app_module.is_configured():
        raise HTTPException(400, "企业微信自建应用未配置完整")

    success = wecom_app_module.send_text("✅ 任务机器人自建应用测试成功！")
    if success:
        return {"ok": True, "message": "测试消息已发送"}
    else:
        # 尝试获取当前IP，帮助用户配置白名单
        current_ip = wecom_app_module.get_current_public_ip()
        raise HTTPException(
            500, 
            f"发送测试消息失败。如果是IP白名单问题，请在企业微信管理后台添加此IP: {current_ip}"
        )


# --- 小程序订阅消息管理 API ---

@app.get("/api/wx-subscribe/users")
def get_subscribe_users():
    """获取订阅用户列表"""
    from bot import wx_subscribe
    users = wx_subscribe.get_subscribed_users()
    return {"users": users, "total": len(users)}


@app.post("/api/wx-subscribe/users")
def add_subscribe_user(body: dict, openid: str = Depends(_get_mini_user)):
    """添加订阅用户（从小程序端调用）"""
    from bot import wx_subscribe
    template_id = body.get("template_id", "")
    if not template_id:
        raise HTTPException(400, "缺少 template_id")

    success = wx_subscribe.add_subscribed_user(openid, template_id)
    return {"ok": success}


@app.delete("/api/wx-subscribe/users/{user_openid}")
def remove_subscribe_user(user_openid: str):
    """移除订阅用户"""
    from bot import wx_subscribe
    success = wx_subscribe.remove_subscribed_user(user_openid)
    return {"ok": success}


@app.post("/api/wx-subscribe/test")
def test_subscribe_message(body: dict):
    """测试订阅消息推送"""
    from bot import wx_subscribe

    openid = body.get("openid", "")
    template_id = body.get("template_id", "")

    if not openid or not template_id:
        raise HTTPException(400, "缺少 openid 或 template_id")

    data = {
        "thing1": {"value": "测试消息"},
        "thing2": {"value": "这是一条测试订阅消息"},
        "time3": {"value": __import__("time").strftime("%Y-%m-%d %H:%M")}
    }

    success = wx_subscribe.send_subscribe_message(openid, template_id, data)
    if success:
        return {"ok": True, "message": "测试消息已发送"}
    else:
        raise HTTPException(500, "发送测试消息失败")


# --- 企业微信回调处理 ---

@app.get("/api/wecom/callback")
def wecom_callback_verify(msg_signature: str, timestamp: str, nonce: str, echostr: str):
    """企业微信回调 URL 验证（GET 请求）"""
    from bot import wecom_callback
    
    try:
        result = wecom_callback.verify_callback(msg_signature, timestamp, nonce, echostr)
        return Response(content=result, media_type="text/plain")
    except Exception as e:
        logger.exception("WeCom callback verification failed")
        raise HTTPException(403, "验证失败")


@app.post("/api/wecom/callback")
async def wecom_callback_message(
    request: Request,
    msg_signature: str,
    timestamp: str,
    nonce: str
):
    """企业微信消息回调（POST 请求）"""
    from bot import wecom_callback
    
    try:
        body = await request.body()
        result = await wecom_callback.handle_message(
            msg_signature, timestamp, nonce, body.decode("utf-8")
        )
        return Response(content=result, media_type="text/plain")
    except Exception as e:
        logger.exception("WeCom callback message handling failed")
        raise HTTPException(500, "处理失败")


# --------------------------------------------------------------- 周期任务模块
# --------------------------------------------------------------- 周期工作模块（明细表模式）


@app.get("/api/recurring/works")
def recurring_list_works(assignee: str | None = None):
    from bot.recurring import list_works

    return {"items": list_works(assignee)}


@app.post("/api/recurring/works")
def recurring_create_work(body: dict):
    from bot.recurring import create_work

    try:
        return create_work(body or {})
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/recurring/works/{work_id}")
def recurring_update_work(work_id: int, body: dict):
    from bot.recurring import update_work

    try:
        return update_work(work_id, body or {})
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/recurring/works/{work_id}")
def recurring_delete_work(work_id: int):
    from bot.recurring import delete_work

    try:
        delete_work(work_id)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/recurring/works/{work_id}/log")
def recurring_add_log(work_id: int, body: dict):
    from bot.recurring import add_log

    try:
        return add_log(work_id, (body or {}).get("content") or "", (body or {}).get("recorded_by") or "后台")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/recurring/workbook")
def recurring_download_workbook():
    from bot.recurring import workbook_file_path

    path = workbook_file_path()
    return FileResponse(path, filename="周期工作明细表.xlsx", media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.get("/api/recurring/workbook/sheets")
def recurring_workbook_sheets():
    from bot.recurring import workbook_sheets

    return {"sheets": workbook_sheets()}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
