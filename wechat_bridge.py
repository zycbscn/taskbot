"""
微信群消息桥接模块
通过调用 demand_system 的 API 发送消息到微信群
"""
import logging
import requests
from typing import Optional

logger = logging.getLogger(__name__)

# demand_system API 地址
DEMAND_SYSTEM_API = "http://localhost:5000/api"


def send_message_to_wechat_group(message: str, group: Optional[str] = None) -> dict:
    """
    发送消息到微信群
    
    Args:
        message: 消息内容
        group: 群组名称（可选，不填则发送到所有群组）
    
    Returns:
        dict: 发送结果
    """
    try:
        payload = {"message": message}
        if group:
            payload["group"] = group
        
        response = requests.post(
            f"{DEMAND_SYSTEM_API}/wechat/send",
            json=payload,
            timeout=10
        )
        response.raise_for_status()
        
        result = response.json()
        logger.info(f"Message sent to WeChat: {result}")
        return result
    
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send message to WeChat: {e}")
        return {"success": False, "error": str(e)}


def get_wechat_groups() -> dict:
    """
    获取所有微信群列表
    
    Returns:
        dict: 群组列表
    """
    try:
        response = requests.get(
            f"{DEMAND_SYSTEM_API}/wechat/groups",
            timeout=10
        )
        response.raise_for_status()
        
        result = response.json()
        logger.info(f"WeChat groups: {result}")
        return result
    
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to get WeChat groups: {e}")
        return {"success": False, "error": str(e)}


def send_image_to_wechat_group(image_url: str, group: Optional[str] = None, caption: Optional[str] = None) -> dict:
    """
    发送图片到微信群
    
    Args:
        image_url: 图片URL
        group: 群组名称（可选）
        caption: 图片说明（可选）
    
    Returns:
        dict: 发送结果
    """
    try:
        payload = {"image_url": image_url}
        if group:
            payload["group"] = group
        if caption:
            payload["caption"] = caption
        
        response = requests.post(
            f"{DEMAND_SYSTEM_API}/wechat/send/image",
            json=payload,
            timeout=10
        )
        response.raise_for_status()
        
        result = response.json()
        logger.info(f"Image sent to WeChat: {result}")
        return result
    
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send image to WeChat: {e}")
        return {"success": False, "error": str(e)}


def send_file_to_wechat_group(file_url: str, filename: str, group: Optional[str] = None) -> dict:
    """
    发送文件到微信群
    
    Args:
        file_url: 文件URL
        filename: 文件名
        group: 群组名称（可选）
    
    Returns:
        dict: 发送结果
    """
    try:
        payload = {
            "file_url": file_url,
            "filename": filename
        }
        if group:
            payload["group"] = group
        
        response = requests.post(
            f"{DEMAND_SYSTEM_API}/wechat/send/file",
            json=payload,
            timeout=10
        )
        response.raise_for_status()
        
        result = response.json()
        logger.info(f"File sent to WeChat: {result}")
        return result
    
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send file to WeChat: {e}")
        return {"success": False, "error": str(e)}
