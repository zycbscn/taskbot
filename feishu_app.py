import io
import json
import logging

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateFileRequest,
    CreateFileRequestBody,
    CreateImageRequest,
    CreateImageRequestBody,
    CreateMessageRequest,
    CreateMessageRequestBody,
)

import config
from database import SessionLocal
from models import Setting

logger = logging.getLogger(__name__)

_client = None

TARGET_KEY = "feishu_notify_open_id"


def client() -> lark.Client:
    global _client
    if _client is None:
        _client = (
            lark.Client.builder()
            .app_id(config.FEISHU_APP_ID)
            .app_secret(config.FEISHU_APP_SECRET)
            .log_level(lark.LogLevel.WARNING)
            .build()
        )
    return _client


def channel_available() -> bool:
    return bool(config.FEISHU_APP_ID and config.FEISHU_APP_SECRET)


def get_notify_target() -> str | None:
    with SessionLocal() as session:
        row = session.get(Setting, TARGET_KEY)
        return row.value if row and row.value else None


def set_notify_target(open_id: str) -> None:
    with SessionLocal() as session:
        row = session.get(Setting, TARGET_KEY)
        if row is None:
            session.add(Setting(key=TARGET_KEY, value=open_id))
        else:
            row.value = open_id
        session.commit()


def _send(receive_id: str, msg_type: str, content: dict) -> None:
    """发送飞书消息"""
    body = (
        CreateMessageRequestBody.builder()
        .receive_id(receive_id)
        .msg_type(msg_type)
        .content(json.dumps(content, ensure_ascii=False))
        .build()
    )
    req = (
        CreateMessageRequest.builder()
        .receive_id_type("open_id")
        .request_body(body)
        .build()
    )
    resp = client().im.v1.message.create(req)
    if not resp.success():
        raise RuntimeError(f"send message failed: {resp.code} {resp.msg}")


def send_text(receive_id: str, text: str) -> None:
    _send(receive_id, "text", {"text": text})


def send_image(image_bytes: bytes, receive_id: str) -> None:
    body = (
        CreateImageRequestBody.builder()
        .image_type("message")
        .image(io.BytesIO(image_bytes))
        .build()
    )
    req = CreateImageRequest.builder().request_body(body).build()
    resp = client().im.v1.image.create(req)
    if not resp.success():
        raise RuntimeError(f"upload image failed: {resp.code} {resp.msg}")
    _send(receive_id, "image", {"image_key": resp.data.image_key})


def send_file(file_bytes: bytes, filename: str, receive_id: str) -> None:
    body = (
        CreateFileRequestBody.builder()
        .file_type("stream")
        .file_name(filename)
        .file(io.BytesIO(file_bytes))
        .build()
    )
    req = CreateFileRequest.builder().request_body(body).build()
    resp = client().im.v1.file.create(req)
    if not resp.success():
        raise RuntimeError(f"upload file failed: {resp.code} {resp.msg}")
    _send(receive_id, "file", {"file_key": resp.data.file_key})


def send_card(card: dict, receive_id: str) -> None:
    _send(receive_id, "interactive", card)
