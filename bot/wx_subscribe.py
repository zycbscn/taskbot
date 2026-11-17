"""
微信小程序订阅消息推送模块
通过 subscribeMessage.send API 向用户推送订阅消息
"""
import logging
import time
from typing import Optional

import requests

import config
from database import SessionLocal
from models import Setting

logger = logging.getLogger(__name__)

WX_ACCESS_TOKEN_KEY = "wx_access_token"
WX_SUBSCRIBE_USERS_KEY = "wx_subscribe_users"


def _get_access_token() -> Optional[str]:
    """获取微信 access_token（带缓存）"""
    if not config.WX_MINI_APP_ID or not config.WX_MINI_APP_SECRET:
        logger.warning("WeChat mini app ID or secret not configured")
        return None

    # 检查缓存
    with SessionLocal() as session:
        row = session.get(Setting, WX_ACCESS_TOKEN_KEY)
        if row and row.value:
            try:
                import json
                data = json.loads(row.value)
                if data.get("expires_at", 0) > time.time() + 60:
                    return data["token"]
            except (ValueError, TypeError, KeyError):
                pass

    # 请求新 token
    url = "https://api.weixin.qq.com/cgi-bin/token"
    params = {
        "grant_type": "client_credential",
        "appid": config.WX_MINI_APP_ID,
        "secret": config.WX_MINI_APP_SECRET,
    }

    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if "access_token" not in data:
            logger.error("Failed to get access token: %s", data.get("errmsg", "unknown"))
            return None

        token = data["access_token"]
        expires_in = data.get("expires_in", 7200)

        # 缓存 token
        import json
        cache_data = {
            "token": token,
            "expires_at": time.time() + expires_in
        }
        with SessionLocal() as session:
            row = session.get(Setting, WX_ACCESS_TOKEN_KEY)
            value = json.dumps(cache_data)
            if row is None:
                session.add(Setting(key=WX_ACCESS_TOKEN_KEY, value=value))
            else:
                row.value = value
            session.commit()

        logger.info("WeChat access token refreshed, expires in %d seconds", expires_in)
        return token

    except Exception:
        logger.exception("Failed to get WeChat access token")
        return None


def get_subscribed_users() -> list:
    """获取已订阅用户列表"""
    import json
    with SessionLocal() as session:
        row = session.get(Setting, WX_SUBSCRIBE_USERS_KEY)
        if row and row.value:
            try:
                return json.loads(row.value)
            except (ValueError, TypeError):
                pass
    return []


def add_subscribed_user(openid: str, template_id: str) -> bool:
    """添加订阅用户"""
    import json
    users = get_subscribed_users()

    # 检查是否已存在
    for user in users:
        if user["openid"] == openid:
            user["template_id"] = template_id
            user["subscribed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _save_subscribed_users(users)
            return True

    # 新增
    users.append({
        "openid": openid,
        "template_id": template_id,
        "subscribed_at": time.strftime("%Y-%m-%d %H:%M:%S")
    })
    _save_subscribed_users(users)
    return True


def remove_subscribed_user(openid: str) -> bool:
    """移除订阅用户"""
    users = get_subscribed_users()
    new_users = [u for u in users if u["openid"] != openid]
    if len(new_users) < len(users):
        _save_subscribed_users(new_users)
        return True
    return False


def _save_subscribed_users(users: list):
    """保存订阅用户列表"""
    import json
    with SessionLocal() as session:
        row = session.get(Setting, WX_SUBSCRIBE_USERS_KEY)
        value = json.dumps(users, ensure_ascii=False)
        if row is None:
            session.add(Setting(key=WX_SUBSCRIBE_USERS_KEY, value=value))
        else:
            row.value = value
        session.commit()


def send_subscribe_message(
    openid: str,
    template_id: str,
    data: dict,
    page: str = "pages/index/index"
) -> bool:
    """发送订阅消息"""
    access_token = _get_access_token()
    if not access_token:
        return False

    url = f"https://api.weixin.qq.com/cgi-bin/message/subscribe/send?access_token={access_token}"
    payload = {
        "touser": openid,
        "template_id": template_id,
        "page": page,
        "data": data
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        result = resp.json()

        if result.get("errcode") == 0:
            logger.info("Subscribe message sent to %s", openid)
            return True
        else:
            logger.error("Send subscribe message failed: %s", result.get("errmsg", "unknown"))
            return False

    except Exception:
        logger.exception("Failed to send subscribe message")
        return False


def broadcast_report(title: str, content: str, template_id: str = "") -> int:
    """向所有订阅用户广播通报消息
    
    Args:
        title: 消息标题
        content: 消息内容
        template_id: 模板ID（如果不传，使用用户订阅时的模板ID）
    
    Returns:
        成功发送的数量
    """
    users = get_subscribed_users()
    if not users:
        logger.info("No subscribed users to broadcast")
        return 0

    success_count = 0
    for user in users:
        tid = template_id or user.get("template_id", "")
        if not tid:
            logger.warning("No template_id for user %s, skipping", user.get("openid", ""))
            continue

        # 构建消息数据（根据模板字段调整）
        data = {
            "thing1": {"value": title[:20]},
            "thing2": {"value": content[:20]},
            "time3": {"value": time.strftime("%Y-%m-%d %H:%M")}
        }

        if send_subscribe_message(user["openid"], tid, data):
            success_count += 1

    logger.info("Broadcast complete: %d/%d messages sent", success_count, len(users))
    return success_count
