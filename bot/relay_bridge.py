"""IM Relay 桥接：把任务通报/提醒推送到企业微信真实群。"""

from __future__ import annotations

import logging
import os
from datetime import date

import requests

logger = logging.getLogger(__name__)

BASE_URL = os.getenv("RELAY_BASE_URL", "http://127.0.0.1:8010").rstrip("/")
TOKEN = os.getenv("RELAY_ADMIN_TOKEN", "dev-admin-token")
CLIENT_UID = os.getenv("RELAY_CLIENT_UID", "agent-local:client-local")
GROUP_IDS = [item.strip() for item in os.getenv("RELAY_GROUP_IDS", "").split(",") if item.strip()]
ENABLED = os.getenv("RELAY_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
TIMEOUT = float(os.getenv("RELAY_TIMEOUT", "10"))


def is_enabled() -> bool:
    return ENABLED


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def _bound_groups(team_code: str) -> list[str]:
    """Relay 中绑定给指定团队的群。"""
    try:
        response = requests.get(
            f"{BASE_URL}/api/team-groups", headers=_headers(), timeout=TIMEOUT
        )
        response.raise_for_status()
        items = response.json().get("items", [])
        return [
            item["conversation_id"]
            for item in items
            if str(item.get("team_code") or "") == team_code
        ]
    except Exception:
        logger.exception("relay_bridge: resolve bound groups failed")
        return []


def resolve_groups() -> list[str]:
    from bot.context import get_team
    from bot.teams import get_team_code

    team_code = get_team_code(get_team())

    try:
        from bot.relay_groups import get_group_ids

        selected = get_group_ids()
    except Exception:
        selected = []
    if selected:
        return selected
    if GROUP_IDS:
        return GROUP_IDS

    if team_code != "default":
        bound = _bound_groups(team_code)
        if not bound:
            logger.warning(
                "relay_bridge: team %s has no bound group, skip push", team_code
            )
        return bound

    try:
        response = requests.get(
            f"{BASE_URL}/api/conversations",
            headers=_headers(),
            params={"client_uid": CLIENT_UID, "conversation_type": "group"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        items = response.json().get("items", [])
        return [item["conversation_id"] for item in items if item.get("sendable", True)]
    except Exception:
        logger.exception("relay_bridge: resolve groups failed")
        return []


def list_relay_groups() -> list[dict]:
    try:
        response = requests.get(
            f"{BASE_URL}/api/conversations",
            headers=_headers(),
            params={"conversation_type": "group"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        items = response.json().get("items", [])
    except Exception:
        logger.exception("relay_bridge: list groups failed")
        return []
    result = []
    for item in items:
        conversation_id = str(item.get("conversation_id") or "")
        if not conversation_id:
            continue
        result.append(
            {
                "conversation_id": conversation_id,
                "conversation_name": str(item.get("conversation_name") or conversation_id),
                "sendable": bool(item.get("sendable", True)),
            }
        )
    return result


def _send(action_type: str, content: str, groups: list[str] | None, key: str) -> int:
    if not ENABLED:
        return 0
    targets = groups or resolve_groups()
    sent = 0
    for group_id in targets:
        payload = {
            "client_uid": CLIENT_UID,
            "conversation_id": group_id,
            "conversation_type": "group",
            "action_type": action_type,
            "content": content,
            "idempotency_key": f"{key}:{group_id}",
        }
        try:
            response = requests.post(
                f"{BASE_URL}/api/send", headers=_headers(), json=payload, timeout=TIMEOUT
            )
            response.raise_for_status()
            sent += 1
        except Exception as exc:
            logger.warning("relay_bridge: send to %s failed: %s", group_id, exc)
    if sent:
        logger.info("relay_bridge: %s delivered to %d group(s)", action_type, sent)
    return sent


def _members(conversation_id: str) -> list[dict]:
    try:
        response = requests.get(
            f"{BASE_URL}/api/conversation-members",
            headers=_headers(),
            params={"conversation_id": conversation_id, "client_uid": CLIENT_UID},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        return response.json().get("items", [])
    except Exception:
        logger.exception("relay_bridge: fetch members failed for %s", conversation_id)
        return []


def send_at(
    content: str,
    names: list[str],
    groups: list[str] | None = None,
    key: str | None = None,
) -> int:
    if not content.strip() or not names:
        return 0
    try:
        from bot.aliases import get_aliases

        aliases = get_aliases()
    except Exception:
        aliases = {}
    wanted = {str(aliases.get(name, name)).strip() for name in names}
    wanted = {name for name in wanted if name}

    def _matched(member_name: str) -> bool:
        member_name = (member_name or "").strip()
        if not member_name:
            return False
        for name in wanted:
            if member_name == name or name in member_name or member_name in name:
                return True
        return False

    targets = groups or resolve_groups()
    sent = 0
    for group_id in targets:
        members = _members(group_id)
        user_ids = [
            str(member.get("user_id"))
            for member in members
            if _matched(str(member.get("name") or ""))
        ]
        if not user_ids:
            logger.info("relay_bridge: no matched members in %s", group_id)
            continue
        payload = {
            "client_uid": CLIENT_UID,
            "conversation_id": group_id,
            "conversation_type": "group",
            "action_type": "send_text",
            "content": content,
            "at_user_ids": user_ids,
            "at_all": False,
            "idempotency_key": f"{key or 'taskbot-at'}:{group_id}",
        }
        try:
            response = requests.post(
                f"{BASE_URL}/api/send", headers=_headers(), json=payload, timeout=TIMEOUT
            )
            response.raise_for_status()
            sent += 1
        except Exception as exc:
            logger.warning("relay_bridge: at-message to %s failed: %s", group_id, exc)
    return sent


def send_text(content: str, groups: list[str] | None = None, key: str | None = None) -> int:
    if not content.strip():
        return 0
    return _send("send_text", content, groups, key or f"taskbot-text-{date.today().isoformat()}")


def _upload(data: bytes, filename: str, content_type: str, kind: str) -> str:
    try:
        response = requests.post(
            f"{BASE_URL}/v1/media",
            headers=_headers(),
            files={"file": (filename, data, content_type)},
            data={"client_uid": CLIENT_UID, "kind": kind},
            timeout=max(TIMEOUT, 30),
        )
        response.raise_for_status()
        return str(response.json()["media_id"])
    except Exception:
        logger.exception("relay_bridge: upload %s failed", kind)
        return ""


def _send_media(
    media_id: str,
    action_type: str,
    groups: list[str] | None,
    key: str | None,
    filename: str = "",
) -> int:
    if not media_id:
        return 0
    targets = groups or resolve_groups()
    sent = 0
    for group_id in targets:
        payload = {
            "client_uid": CLIENT_UID,
            "conversation_id": group_id,
            "conversation_type": "group",
            "action_type": action_type,
            "media_id": media_id,
            "idempotency_key": f"{key or action_type}:{group_id}",
        }
        if filename:
            payload["filename"] = filename
        try:
            response = requests.post(
                f"{BASE_URL}/api/send", headers=_headers(), json=payload, timeout=TIMEOUT
            )
            response.raise_for_status()
            sent += 1
        except Exception as exc:
            logger.warning("relay_bridge: %s to %s failed: %s", action_type, group_id, exc)
    return sent


def send_image(png_bytes: bytes, groups: list[str] | None = None, key: str | None = None) -> int:
    if not png_bytes:
        return 0
    media_id = _upload(png_bytes, "report.png", "image/png", "image")
    return _send_media(media_id, "send_image", groups, key)


def send_file(
    data: bytes,
    filename: str,
    groups: list[str] | None = None,
    key: str | None = None,
) -> int:
    if not data:
        return 0
    content_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if filename.lower().endswith(".xlsx")
        else "application/octet-stream"
    )
    media_id = _upload(data, filename, content_type, "file")
    return _send_media(media_id, "send_file", groups, key, filename)

def refresh_directory() -> bool:
    """请求 Agent 重新采集企业微信群目录。"""
    try:
        response = requests.post(
            f"{BASE_URL}/api/agent/refresh-directory",
            headers=_headers(),
            json={"client_uid": CLIENT_UID},
            timeout=TIMEOUT,
        )
        return response.ok
    except Exception:
        logger.exception("relay_bridge: refresh directory failed")
        return False