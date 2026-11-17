"""
企业微信群机器人 Webhook 转发模块
通过 Webhook URL 将通报消息发送到企业微信群
"""
import base64
import hashlib
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)


def send_text(webhook_url: str, content: str, mentioned_list: Optional[list] = None) -> bool:
    """发送文本消息到企业微信群"""
    if not webhook_url:
        logger.warning("WeCom webhook URL not configured")
        return False

    payload = {
        "msgtype": "text",
        "text": {
            "content": content
        }
    }

    if mentioned_list:
        payload["text"]["mentioned_list"] = mentioned_list

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if data.get("errcode") == 0:
            logger.info("WeCom text message sent successfully")
            return True
        else:
            logger.error("WeCom send failed: %s", data.get("errmsg", "unknown error"))
            return False
    except Exception:
        logger.exception("WeCom send_text failed")
        return False


def send_markdown(webhook_url: str, content: str) -> bool:
    """发送 Markdown 消息到企业微信群"""
    if not webhook_url:
        logger.warning("WeCom webhook URL not configured")
        return False

    payload = {
        "msgtype": "markdown",
        "markdown": {
            "content": content
        }
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if data.get("errcode") == 0:
            logger.info("WeCom markdown message sent successfully")
            return True
        else:
            logger.error("WeCom send markdown failed: %s", data.get("errmsg", "unknown error"))
            return False
    except Exception:
        logger.exception("WeCom send_markdown failed")
        return False


def send_image(webhook_url: str, image_bytes: bytes) -> bool:
    """发送图片消息到企业微信群（base64 编码）"""
    if not webhook_url:
        logger.warning("WeCom webhook URL not configured")
        return False

    image_base64 = base64.b64encode(image_bytes).decode("utf-8")
    image_md5 = hashlib.md5(image_bytes).hexdigest()

    payload = {
        "msgtype": "image",
        "image": {
            "base64": image_base64,
            "md5": image_md5
        }
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if data.get("errcode") == 0:
            logger.info("WeCom image message sent successfully")
            return True
        else:
            logger.error("WeCom send image failed: %s", data.get("errmsg", "unknown error"))
            return False
    except Exception:
        logger.exception("WeCom send_image failed")
        return False


def send_news(webhook_url: str, title: str, description: str, url: str, picurl: str = "") -> bool:
    """发送图文消息到企业微信群"""
    if not webhook_url:
        logger.warning("WeCom webhook URL not configured")
        return False

    payload = {
        "msgtype": "news",
        "news": {
            "articles": [
                {
                    "title": title,
                    "description": description,
                    "url": url,
                    "picurl": picurl
                }
            ]
        }
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if data.get("errcode") == 0:
            logger.info("WeCom news message sent successfully")
            return True
        else:
            logger.error("WeCom send news failed: %s", data.get("errmsg", "unknown error"))
            return False
    except Exception:
        logger.exception("WeCom send_news failed")
        return False
