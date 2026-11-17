"""
企业微信模块 - 使用 HTTP API 发送消息（单向通道）
注意：企业微信官方不支持 WebSocket 长连接，接收消息需要回调 URL（公网 IP）
本模块仅实现发送功能，接收消息请使用飞书通道
"""
import io
import json
import logging
import time
from typing import Optional

import requests

import config
from database import SessionLocal
from models import Setting

logger = logging.getLogger(__name__)

TARGET_KEY = "wecom_notify_user_id"

# Access token 缓存
_access_token_cache = {
    "token": "",
    "expires_at": 0,
}


def channel_available() -> bool:
    """检查企业微信通道是否可用"""
    return bool(config.WECOM_CORP_ID and config.WECOM_SECRET and config.WECOM_AGENT_ID)


def is_configured() -> bool:
    """检查企业微信是否已配置（包括用户 ID）"""
    return channel_available() and bool(config.WECOM_USER_IDS)


def get_notify_target() -> Optional[str]:
    """获取通知目标用户 ID"""
    with SessionLocal() as session:
        row = session.get(Setting, TARGET_KEY)
        return row.value if row and row.value else None


def set_notify_target(user_id: str) -> None:
    """设置通知目标用户 ID"""
    with SessionLocal() as session:
        row = session.get(Setting, TARGET_KEY)
        if row is None:
            session.add(Setting(key=TARGET_KEY, value=user_id))
        else:
            row.value = user_id
        session.commit()


def _get_access_token() -> str:
    """获取企业微信 access_token"""
    global _access_token_cache
    
    # 检查缓存是否有效
    if _access_token_cache["token"] and time.time() < _access_token_cache["expires_at"]:
        return _access_token_cache["token"]
    
    # 请求新的 token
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
            raise RuntimeError(f"获取 access_token 失败: {data.get('errmsg')}")
        
        token = data["access_token"]
        expires_in = data.get("expires_in", 7200)
        
        # 更新缓存（提前 5 分钟过期）
        _access_token_cache["token"] = token
        _access_token_cache["expires_at"] = time.time() + expires_in - 300
        
        logger.info("WeCom access token refreshed, expires in %d seconds", expires_in)
        return token
        
    except Exception as e:
        logger.exception("Failed to get WeCom access token")
        raise


def _upload_media(media_type: str, file_bytes: bytes, filename: str = "") -> str:
    """上传媒体文件到企业微信，返回 media_id"""
    access_token = _get_access_token()
    url = f"https://qyapi.weixin.qq.com/cgi-bin/media/upload?access_token={access_token}&type={media_type}"
    
    files = {
        "media": (filename or "file", io.BytesIO(file_bytes))
    }
    
    try:
        resp = requests.post(url, files=files, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        
        if data.get("errcode") != 0:
            raise RuntimeError(f"上传媒体文件失败: {data.get('errmsg')}")
        
        media_id = data["media_id"]
        logger.info("Media uploaded: type=%s, media_id=%s", media_type, media_id)
        return media_id
        
    except Exception as e:
        logger.exception("Failed to upload media")
        raise


def send_text(text: str, user_id: Optional[str] = None) -> None:
    """发送文本消息"""
    if user_id is None:
        user_id = config.WECOM_USER_IDS
    if not user_id:
        raise RuntimeError("未配置企业微信用户 ID")
    
    access_token = _get_access_token()
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    
    payload = {
        "touser": user_id,
        "msgtype": "text",
        "agentid": int(config.WECOM_AGENT_ID),
        "text": {
            "content": text
        }
    }
    
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        
        if data.get("errcode") != 0:
            raise RuntimeError(f"发送文本消息失败: {data.get('errmsg')}")
        
        logger.info("Text message sent to %s", user_id)
        
    except Exception as e:
        logger.exception("Failed to send text message")
        raise


def send_image(image_bytes: bytes, user_id: Optional[str] = None) -> None:
    """发送图片消息"""
    if user_id is None:
        user_id = config.WECOM_USER_IDS
    if not user_id:
        raise RuntimeError("未配置企业微信用户 ID")
    
    # 先上传图片获取 media_id
    media_id = _upload_media("image", image_bytes, "image.png")
    
    # 发送图片消息
    access_token = _get_access_token()
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    
    payload = {
        "touser": user_id,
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
        
        if data.get("errcode") != 0:
            raise RuntimeError(f"发送图片消息失败: {data.get('errmsg')}")
        
        logger.info("Image message sent to %s", user_id)
        
    except Exception as e:
        logger.exception("Failed to send image message")
        raise


def send_file(file_bytes: bytes, filename: str, user_id: Optional[str] = None) -> None:
    """发送文件消息"""
    if user_id is None:
        user_id = config.WECOM_USER_IDS
    if not user_id:
        raise RuntimeError("未配置企业微信用户 ID")
    
    # 先上传文件获取 media_id
    media_id = _upload_media("file", file_bytes, filename)
    
    # 发送文件消息
    access_token = _get_access_token()
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    
    payload = {
        "touser": user_id,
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
        
        if data.get("errcode") != 0:
            raise RuntimeError(f"发送文件消息失败: {data.get('errmsg')}")
        
        logger.info("File message sent to %s: %s", user_id, filename)
        
    except Exception as e:
        logger.exception("Failed to send file message")
        raise


def send_markdown(content: str, user_id: Optional[str] = None) -> None:
    """发送 Markdown 消息"""
    if user_id is None:
        user_id = config.WECOM_USER_IDS
    if not user_id:
        raise RuntimeError("未配置企业微信用户 ID")
    
    access_token = _get_access_token()
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={access_token}"
    
    payload = {
        "touser": user_id,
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
        
        if data.get("errcode") != 0:
            raise RuntimeError(f"发送 Markdown 消息失败: {data.get('errmsg')}")
        
        logger.info("Markdown message sent to %s", user_id)
        
    except Exception as e:
        logger.exception("Failed to send markdown message")
        raise

