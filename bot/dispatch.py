import asyncio
import logging

import feishu_app
from bot.export import build_detail_text, build_detail_xlsx
from bot.report_image import build_report_image, build_statistics_image
from bot.service import build_overdue_reminder, build_report_text, has_urgent_tasks
from bot import wx_subscribe
from bot import relay_bridge
from bot import notify

logger = logging.getLogger(__name__)


async def _push_relay(text: str, kind: str) -> None:
    if not relay_bridge.is_enabled():
        return
    try:
        await asyncio.to_thread(relay_bridge.send_text, text, None, f"taskbot-{kind}")
        logger.info("relay_bridge: %s pushed", kind)
    except Exception:
        logger.exception("relay_bridge: %s push failed", kind)


async def _push_relay_image(kind: str) -> bool:
    if not relay_bridge.is_enabled():
        return False
    try:
        from datetime import datetime

        if kind == "statistics":
            data, _ = await asyncio.to_thread(build_statistics_image)
        else:
            data, _ = await asyncio.to_thread(build_report_image, kind)
        key = f"taskbot-{kind}-{datetime.now().strftime('%Y%m%d%H%M')}"
        sent = await asyncio.to_thread(relay_bridge.send_image, data, None, key)
        logger.info("relay_bridge: %s image pushed to %s groups", kind, sent)
        return bool(sent)
    except Exception:
        logger.exception("relay_bridge: %s image push failed", kind)
        return False


async def _push_relay_file(kind: str) -> bool:
    if not relay_bridge.is_enabled():
        return False
    try:
        from datetime import datetime

        data, filename = await asyncio.to_thread(build_detail_xlsx)
        key = f"taskbot-{kind}-{datetime.now().strftime('%Y%m%d%H%M')}"
        sent = await asyncio.to_thread(relay_bridge.send_file, data, filename, None, key)
        logger.info("relay_bridge: %s file pushed to %s groups", kind, sent)
        return bool(sent)
    except Exception:
        logger.exception("relay_bridge: %s file push failed", kind)
        return False


def _get_all_targets() -> list[tuple[str, str]]:
    """获取所有通道的通知目标"""
    targets = []
    
    feishu_target = feishu_app.get_notify_target()
    if feishu_target and feishu_app.channel_available():
        targets.append(("feishu", feishu_target))
    
    return targets


async def push_report() -> bool:
    channels = notify.get_channels("report")
    success = False
    if "wecom" in channels:
        if await _push_relay_image("report"):
            success = True
    targets = _get_all_targets() if "feishu" in channels else []
    image_bytes = None
    for channel, target in targets:
        try:
            if image_bytes is None:
                image_bytes, _ = await asyncio.to_thread(build_report_image)
            await asyncio.to_thread(feishu_app.send_image, image_bytes, target)
            logger.info("daily report sent as HD image to %s", channel)
            success = True
        except Exception:
            logger.exception("image report failed for %s, fallback to text", channel)
            try:
                await asyncio.to_thread(feishu_app.send_text, target, build_report_text())
                logger.info("daily report sent as text to %s", channel)
                success = True
            except Exception:
                logger.exception("text report failed for %s", channel)
    
    # 推送到小程序订阅消息
    try:
        text_report = build_report_text()
        count = await asyncio.to_thread(
            wx_subscribe.broadcast_report, "任务通报", text_report[:20]
        )
        if count > 0:
            logger.info("daily report broadcast to %d WeChat mini users", count)
    except Exception:
        logger.exception("failed to broadcast report to WeChat mini users")
    
    return success


async def push_overdue_reminder() -> bool:
    if not has_urgent_tasks():
        return False
    channels = notify.get_channels("reminder")
    success = False
    if "wecom" in channels:
        if await _push_relay_image("remind"):
            success = True
        try:
            from datetime import datetime

            from bot.service import urgent_assignees

            names = await asyncio.to_thread(urgent_assignees)
            if names:
                text = "⏰ 以下任务已逾期或今日到期，请及时推进并反馈进展。"
                sent = await asyncio.to_thread(
                    relay_bridge.send_at,
                    text,
                    names,
                    None,
                    f"taskbot-remind-at-{datetime.now().strftime('%Y%m%d%H%M')}",
                )
                if sent:
                    success = True
                    logger.info("reminder @ sent to %s groups, assignees=%s", sent, names)
        except Exception:
            logger.exception("reminder @ push failed")
    targets = _get_all_targets() if "feishu" in channels else []
    image_bytes = None
    for channel, target in targets:
        try:
            if image_bytes is None:
                image_bytes, _ = await asyncio.to_thread(build_report_image, "remind")
            await asyncio.to_thread(feishu_app.send_image, image_bytes, target)
            logger.info("overdue reminder sent as HD image to %s", channel)
            success = True
        except Exception:
            logger.exception("image reminder failed for %s, fallback to text", channel)
            try:
                await asyncio.to_thread(feishu_app.send_text, target, build_overdue_reminder())
                logger.info("overdue reminder sent as text to %s", channel)
                success = True
            except Exception:
                logger.exception("text reminder failed for %s", channel)
    
    # 推送到小程序订阅消息
    try:
        text_reminder = build_overdue_reminder()
        count = await asyncio.to_thread(
            wx_subscribe.broadcast_report, "逾期提醒", text_reminder[:20]
        )
        if count > 0:
            logger.info("overdue reminder broadcast to %d WeChat mini users", count)
    except Exception:
        logger.exception("failed to broadcast overdue reminder to WeChat mini users")
    
    return success


async def push_detail() -> bool:
    channels = notify.get_channels("detail")
    success = False
    if "wecom" in channels:
        if await _push_relay_file("detail"):
            success = True
    targets = _get_all_targets() if "feishu" in channels else []
    image_bytes = None
    for channel, target in targets:
        try:
            file_bytes, filename = await asyncio.to_thread(build_detail_xlsx)
            await asyncio.to_thread(feishu_app.send_file, file_bytes, filename, target)
            await asyncio.to_thread(
                feishu_app.send_text, target, f"任务明细已生成：{filename}"
            )
            success = True
        except Exception:
            logger.exception("detail file failed for %s, fallback to text", channel)
            try:
                await asyncio.to_thread(feishu_app.send_text, target, build_detail_text())
                success = True
            except Exception:
                logger.exception("text detail failed for %s", channel)
    
    # 推送到小程序订阅消息
    try:
        text_detail = build_detail_text()
        count = await asyncio.to_thread(
            wx_subscribe.broadcast_report, "任务明细", text_detail[:20]
        )
        if count > 0:
            logger.info("detail broadcast to %d WeChat mini users", count)
    except Exception:
        logger.exception("failed to broadcast detail to WeChat mini users")
    
    return success


async def push_statistics() -> bool:
    channels = notify.get_channels("statistics")
    success = False
    if "wecom" in channels:
        if await _push_relay_image("statistics"):
            success = True
    targets = _get_all_targets() if "feishu" in channels else []
    image_bytes = None
    for channel, target in targets:
        try:
            if image_bytes is None:
                image_bytes, _ = await asyncio.to_thread(build_statistics_image)
            await asyncio.to_thread(feishu_app.send_image, image_bytes, target)
            logger.info("statistics report sent as image to %s", channel)
            success = True
        except Exception:
            logger.exception("statistics image failed for %s", channel)
    
    # 推送到小程序订阅消息
    try:
        count = await asyncio.to_thread(
            wx_subscribe.broadcast_report, "统计报表", "统计报表已生成，请查看详情"
        )
        if count > 0:
            logger.info("statistics broadcast to %d WeChat mini users", count)
    except Exception:
        logger.exception("failed to broadcast statistics to WeChat mini users")
    
    return success
