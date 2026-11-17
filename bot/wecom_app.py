"""
企业微信自建应用消息推送模块
通过应用消息 API 向个人发送消息（不依赖群机器人）
支持动态 IP 自动维护白名单
"""
import logging
import time
from typing import Optional

import requests

import config

logger = logging.getLogger(__name__)

# Token 缓存
_access_token_cache = {
    "token": "",
    "expires_at": 0,
}

# IP 缓存
_ip_cache = {
    "current_ip": "",
    "last_check": 0,
    "whitelist_updated": False,
}


def _get_access_token() -> Optional[str]:
    """获取企业微信 access_token（带缓存）"""
    if not config.WECOM_CORP_ID or not config.WECOM_SECRET:
        logger.warning("WeCom corp_id or secret not configured")
        return None

    # 检查缓存
    if _access_token_cache["token"] and _access_token_cache["expires_at"] > time.time() + 60:
        return _access_token_cache["token"]

    url = "https://qyapi.weixin.qq.com/cgi-bin/gettoken"
    params = {
        "corpid": config.WECOM_CORP_ID,
        "corpsecret": config.WECOM_SECRET,
    }

    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode") != 0:
            logger.error("Failed to get WeCom access token: %s", data.get("errmsg", "unknown"))
            return None

        token = data["access_token"]
        expires_in = data.get("expires_in", 7200)

        _access_token_cache["token"] = token
        _access_token_cache["expires_at"] = time.time() + expires_in

        logger.info("WeCom access token refreshed, expires in %d seconds", expires_in)
        
        # 获取 token 成功后，尝试更新 IP 白名单
        _ensure_ip_in_whitelist(token)
        
        return token

    except Exception:
        logger.exception("Failed to get WeCom access token")
        return None


def _get_user_ids() -> list:
    """获取配置的用户ID列表"""
    if not config.WECOM_USER_IDS:
        return []
    return [uid.strip() for uid in config.WECOM_USER_IDS.split(",") if uid.strip()]


def _get_public_ip() -> Optional[str]:
    """获取当前公网 IP"""
    # 缓存 5 分钟
    if _ip_cache["current_ip"] and time.time() - _ip_cache["last_check"] < 300:
        return _ip_cache["current_ip"]
    
    ip_services = [
        "https://api.ipify.org",
        "https://api.ip.sb/ip",
        "https://ipinfo.io/ip",
        "https://checkip.amazonaws.com",
    ]
    
    for service in ip_services:
        try:
            resp = requests.get(service, timeout=5)
            if resp.status_code == 200:
                ip = resp.text.strip()
                if ip and len(ip) < 50:  # 简单验证
                    _ip_cache["current_ip"] = ip
                    _ip_cache["last_check"] = time.time()
                    logger.info("Current public IP: %s", ip)
                    return ip
        except Exception:
            continue
    
    logger.warning("Failed to get public IP from all services")
    return None


def _update_ip_whitelist(access_token: str, ip: str) -> bool:
    """更新企业微信 IP 白名单"""
    url = f"https://qyapi.weixin.qq.com/cgi-bin/agent/set_ip_whitelist?access_token={access_token}"
    payload = {
        "agentid": int(config.WECOM_AGENT_ID),
        "ip_list": [ip]
    }
    
    try:
        resp = requests.post(url, json=payload, timeout=10)
        data = resp.json()
        
        if data.get("errcode") == 0:
            logger.info("WeCom IP whitelist updated: %s", ip)
            _ip_cache["whitelist_updated"] = True
            return True
        else:
            logger.warning("Failed to update IP whitelist: %s", data.get("errmsg", "unknown"))
            return False
    except Exception:
        logger.exception("Failed to update IP whitelist")
        return False


def _ensure_ip_in_whitelist(access_token: str) -> bool:
    """确保当前 IP 在白名单中"""
    current_ip = _get_public_ip()
    if not current_ip:
        return False
    
    # 如果已经更新过且 IP 没变，直接返回
    if _ip_cache["whitelist_updated"] and _ip_cache["current_ip"] == current_ip:
        return True
    
    # 尝试更新白名单
    return _update_ip_whitelist(access_token, current_ip)


def is_configured() -> bool:
    """检查是否已配置企业微信自建应用"""
    return bool(
        config.WECOM_CORP_ID
        and config.WECOM_AGENT_ID
        and config.WECOM_SECRET
        and config.WECOM_USER_IDS
    )


def send_text(content: str, user_ids: Optional[list] = None) -> bool:
    """发送文本消息到个人"""
    if not is_configured():
        logger.warning("WeCom app not configured")
        return False

    access_token = _get_access_token()
    if not access_token:
        return False

    targets = user_ids or _get_user_ids()
    if not targets:
        logger.warning("No target users configured")
        return False

    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    payload = {
        "touser": "|".join(targets),
        "msgtype": "text",
        "agentid": int(config.WECOM_AGENT_ID),
        "text": {
            "content": content
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode") == 0:
            logger.info("WeCom text message sent to %d users", len(targets))
            return True
        elif data.get("errcode") == 60020:
            # IP 白名单错误
            current_ip = _get_public_ip()
            logger.error(
                "WeCom IP whitelist error. Current IP: %s. "
                "Please add this IP to WeCom admin console: "
                "应用管理 → 自建应用 → 企业可信IP → 添加 %s",
                current_ip, current_ip
            )
            return False
        else:
            logger.error("WeCom send text failed: %s", data.get("errmsg", "unknown"))
            return False

    except Exception:
        logger.exception("WeCom send_text failed")
        return False


def send_image(image_bytes: bytes, user_ids: Optional[list] = None) -> bool:
    """发送图片消息到个人（先上传获取 media_id，再发送）"""
    if not is_configured():
        logger.warning("WeCom app not configured")
        return False

    access_token = _get_access_token()
    if not access_token:
        return False

    targets = user_ids or _get_user_ids()
    if not targets:
        logger.warning("No target users configured")
        return False

    # 1. 上传图片获取 media_id
    media_id = _upload_media(access_token, image_bytes, "image")
    if not media_id:
        return False

    # 2. 发送图片消息
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    payload = {
        "touser": "|".join(targets),
        "msgtype": "image",
        "agentid": int(config.WECOM_AGENT_ID),
        "image": {
            "media_id": media_id
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode") == 0:
            logger.info("WeCom image message sent to %d users", len(targets))
            return True
        elif data.get("errcode") == 60020:
            current_ip = _get_public_ip()
            logger.error(
                "WeCom IP whitelist error. Current IP: %s. "
                "Please add this IP to WeCom admin console.",
                current_ip
            )
            return False
        else:
            logger.error("WeCom send image failed: %s", data.get("errmsg", "unknown"))
            return False

    except Exception:
        logger.exception("WeCom send_image failed")
        return False


def send_markdown(content: str, user_ids: Optional[list] = None) -> bool:
    """发送 Markdown 消息到个人"""
    if not is_configured():
        logger.warning("WeCom app not configured")
        return False

    access_token = _get_access_token()
    if not access_token:
        return False

    targets = user_ids or _get_user_ids()
    if not targets:
        logger.warning("No target users configured")
        return False

    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    payload = {
        "touser": "|".join(targets),
        "msgtype": "markdown",
        "agentid": int(config.WECOM_AGENT_ID),
        "markdown": {
            "content": content
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode") == 0:
            logger.info("WeCom markdown message sent to %d users", len(targets))
            return True
        elif data.get("errcode") == 60020:
            current_ip = _get_public_ip()
            logger.error(
                "WeCom IP whitelist error. Current IP: %s. "
                "Please add this IP to WeCom admin console.",
                current_ip
            )
            return False
        else:
            logger.error("WeCom send markdown failed: %s", data.get("errmsg", "unknown"))
            return False

    except Exception:
        logger.exception("WeCom send_markdown failed")
        return False


def _upload_media(access_token: str, file_bytes: bytes, media_type: str = "image") -> Optional[str]:
    """上传临时素材，返回 media_id"""
    url = f"https://qyapi.weixin.qq.com/cgi-bin/media/upload?access_token={access_token}&type={media_type}"

    files = {
        "media": ("image.png", file_bytes, "image/png")
    }

    try:
        resp = requests.post(url, files=files, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode", 0) != 0:
            logger.error("WeCom upload media failed: %s", data.get("errmsg", "unknown"))
            return None

        media_id = data.get("media_id")
        logger.info("WeCom media uploaded: %s", media_id)
        return media_id

    except Exception:
        logger.exception("WeCom upload_media failed")
        return None


def send_file(file_bytes: bytes, filename: str, user_ids: Optional[list] = None) -> bool:
    """发送文件消息到个人"""
    if not is_configured():
        logger.warning("WeCom app not configured")
        return False

    access_token = _get_access_token()
    if not access_token:
        return False

    targets = user_ids or _get_user_ids()
    if not targets:
        logger.warning("No target users configured")
        return False

    # 1. 上传文件获取 media_id
    media_id = _upload_media(access_token, file_bytes, "file")
    if not media_id:
        return False

    # 2. 发送文件消息
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    payload = {
        "touser": "|".join(targets),
        "msgtype": "file",
        "agentid": int(config.WECOM_AGENT_ID),
        "file": {
            "media_id": media_id
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("errcode") == 0:
            logger.info("WeCom file message sent to %d users", len(targets))
            return True
        elif data.get("errcode") == 60020:
            current_ip = _get_public_ip()
            logger.error(
                "WeCom IP whitelist error. Current IP: %s. "
                "Please add this IP to WeCom admin console.",
                current_ip
            )
            return False
        else:
            logger.error("WeCom send file failed: %s", data.get("errmsg", "unknown"))
            return False

    except Exception:
        logger.exception("WeCom send_file failed")
        return False


def get_current_public_ip() -> str:
    """获取当前公网IP（供外部调用）"""
    return _get_public_ip() or "unknown"
