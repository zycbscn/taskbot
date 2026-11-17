"""
企业微信回调处理模块
处理企业微信的消息回调，实现双向通信
"""
import hashlib
import base64
import struct
import socket
import logging
import xml.etree.ElementTree as ET
from typing import Optional

import config
from bot import parse, handle_command, build_help_text
from bot.report_image import build_report_image, build_statistics_image
from bot.dispatch import push_detail
from bot import wecom_app

logger = logging.getLogger(__name__)


class WXBizMsgCrypt:
    """企业微信消息加解密类"""
    
    def __init__(self, token: str, encoding_aes_key: str, corp_id: str):
        self.token = token
        self.corp_id = corp_id
        self.aes_key = base64.b64decode(encoding_aes_key + "=")
    
    def verify_url(self, msg_signature: str, timestamp: str, nonce: str, echostr: str) -> str:
        """验证回调URL"""
        if not self._check_signature(msg_signature, timestamp, nonce, echostr):
            raise Exception("签名验证失败")
        
        return self._decrypt(echostr)
    
    def decrypt_msg(self, msg_signature: str, timestamp: str, nonce: str, post_data: str) -> str:
        """解密消息"""
        xml_tree = ET.fromstring(post_data)
        encrypt = xml_tree.find("Encrypt").text
        
        if not self._check_signature(msg_signature, timestamp, nonce, encrypt):
            raise Exception("签名验证失败")
        
        return self._decrypt(encrypt)
    
    def encrypt_msg(self, reply_msg: str, nonce: str, timestamp: Optional[str] = None) -> str:
        """加密消息"""
        import time
        if timestamp is None:
            timestamp = str(int(time.time()))
        
        encrypted = self._encrypt(reply_msg)
        signature = self._gen_signature(timestamp, nonce, encrypted)
        
        return f"""<xml>
<Encrypt><![CDATA[{encrypted}]]></Encrypt>
<MsgSignature><![CDATA[{signature}]]></MsgSignature>
<TimeStamp>{timestamp}</TimeStamp>
<Nonce><![CDATA[{nonce}]]></Nonce>
</xml>"""
    
    def _check_signature(self, msg_signature: str, timestamp: str, nonce: str, encrypt: str) -> bool:
        """检查签名"""
        sort_list = sorted([self.token, timestamp, nonce, encrypt])
        sha1 = hashlib.sha1("".join(sort_list).encode("utf-8")).hexdigest()
        return sha1 == msg_signature
    
    def _gen_signature(self, timestamp: str, nonce: str, encrypt: str) -> str:
        """生成签名"""
        sort_list = sorted([self.token, timestamp, nonce, encrypt])
        return hashlib.sha1("".join(sort_list).encode("utf-8")).hexdigest()
    
    def _decrypt(self, encrypted: str) -> str:
        """解密消息"""
        from Crypto.Cipher import AES
        
        cipher = AES.new(self.aes_key, AES.MODE_CBC, iv=self.aes_key[:16])
        decrypted = cipher.decrypt(base64.b64decode(encrypted))
        
        # 去除补位
        pad = decrypted[-1]
        content = decrypted[:-pad]
        
        # 提取消息内容
        xml_len = socket.ntohl(struct.unpack("I", content[:4])[0])
        xml_content = content[4:4 + xml_len].decode("utf-8")
        from_corp_id = content[4 + xml_len:].decode("utf-8")
        
        if from_corp_id != self.corp_id:
            raise Exception("CorpID 不匹配")
        
        return xml_content
    
    def _encrypt(self, text: str) -> str:
        """加密消息"""
        from Crypto.Cipher import AES
        import os
        
        text_bytes = text.encode("utf-8")
        
        # 生成16字节随机字符串
        random_str = os.urandom(16)
        
        # 计算网络字节序的消息长度
        text_len = struct.pack("!I", len(text_bytes))
        
        # 拼接明文
        plain_text = random_str + text_len + text_bytes + self.corp_id.encode("utf-8")
        
        # PKCS7 补位
        block_size = 32
        pad_len = block_size - (len(plain_text) % block_size)
        plain_text += bytes([pad_len] * pad_len)
        
        # AES 加密
        cipher = AES.new(self.aes_key, AES.MODE_CBC, iv=self.aes_key[:16])
        encrypted = cipher.encrypt(plain_text)
        
        return base64.b64encode(encrypted).decode("utf-8")


# 全局加解密实例
_crypt_instance: Optional[WXBizMsgCrypt] = None


def _get_crypt() -> WXBizMsgCrypt:
    """获取加解密实例"""
    global _crypt_instance
    if _crypt_instance is None:
        if not all([config.WECOM_TOKEN, config.WECOM_ENCODING_AES_KEY, config.WECOM_CORP_ID]):
            raise RuntimeError("企业微信回调配置不完整")
        _crypt_instance = WXBizMsgCrypt(
            config.WECOM_TOKEN,
            config.WECOM_ENCODING_AES_KEY,
            config.WECOM_CORP_ID
        )
    return _crypt_instance


def verify_callback(msg_signature: str, timestamp: str, nonce: str, echostr: str) -> str:
    """验证回调URL"""
    try:
        crypt = _get_crypt()
        return crypt.verify_url(msg_signature, timestamp, nonce, echostr)
    except Exception as e:
        logger.exception("Callback verification failed")
        raise


async def handle_message(msg_signature: str, timestamp: str, nonce: str, post_data: str) -> str:
    """处理接收到的消息"""
    try:
        crypt = _get_crypt()
        
        # 解密消息
        xml_content = crypt.decrypt_msg(msg_signature, timestamp, nonce, post_data)
        logger.debug("Decrypted message: %s", xml_content)
        
        # 解析 XML
        xml_tree = ET.fromstring(xml_content)
        msg_type = xml_tree.find("MsgType").text
        from_user = xml_tree.find("FromUserName").text
        
        # 保存用户 ID 用于后续回复
        wecom_app.set_notify_target(from_user)
        
        # 处理不同类型的消息
        if msg_type == "text":
            content = xml_tree.find("Content").text
            return await _handle_text_message(crypt, nonce, timestamp, from_user, content)
        else:
            logger.warning("Unsupported message type: %s", msg_type)
            return _encrypt_reply(crypt, nonce, timestamp, "暂不支持此类型消息")
    
    except Exception as e:
        logger.exception("Message handling failed")
        return ""


async def _handle_text_message(crypt: WXBizMsgCrypt, nonce: str, timestamp: str, 
                                from_user: str, content: str) -> str:
    """处理文本消息"""
    content = content.strip()
    logger.info("Received text from %s: %s", from_user, content)
    
    # 解析命令
    cmd = parse(content)
    
    # 处理不同的命令
    if cmd.action == "help" or not content:
        reply = build_help_text()
    elif cmd.action == "report":
        try:
            image_bytes, _ = build_report_image("report")
            wecom_app.send_image(image_bytes, from_user)
            reply = "📊 任务通报已发送"
        except Exception as e:
            logger.exception("Failed to send report image")
            reply = f"❌ 发送通报失败: {str(e)}"
    elif cmd.action == "stats":
        try:
            image_bytes, _ = build_statistics_image()
            wecom_app.send_image(image_bytes, from_user)
            reply = "📈 统计报表已发送"
        except Exception as e:
            logger.exception("Failed to send statistics image")
            reply = f"❌ 发送统计报表失败: {str(e)}"
    elif cmd.action == "export":
        try:
            await push_detail(from_user)
            reply = "📄 任务明细已发送"
        except Exception as e:
            logger.exception("Failed to send detail")
            reply = f"❌ 发送任务明细失败: {str(e)}"
    else:
        # 处理其他命令
        reply = handle_command(cmd)
    
    return _encrypt_reply(crypt, nonce, timestamp, reply)


def _encrypt_reply(crypt: WXBizMsgCrypt, nonce: str, timestamp: str, reply: str) -> str:
    """加密回复消息"""
    return crypt.encrypt_msg(reply, nonce, timestamp)
