import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.context import set_team
from bot.dispatch import push_overdue_reminder, push_report, push_statistics
from bot.settings import get_settings
from bot.teams import list_teams

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


def _build_trigger(entry: dict) -> CronTrigger | None:
    t = entry.get("type")
    time_str = entry.get("time", "")
    try:
        h, m = time_str.split(":")
        h, m = int(h), int(m)
    except (ValueError, AttributeError):
        return None
    if t == "daily":
        return CronTrigger(hour=h, minute=m)
    elif t == "weekly":
        days_of_week = entry.get("days_of_week")
        if isinstance(days_of_week, list) and len(days_of_week) > 0:
            dow = days_of_week[0]
            if isinstance(dow, int) and 0 <= dow <= 6:
                return CronTrigger(day_of_week=dow, hour=h, minute=m)
        dow = entry.get("day_of_week")
        if not isinstance(dow, int) or dow < 0 or dow > 6:
            return None
        return CronTrigger(day_of_week=dow, hour=h, minute=m)
    elif t == "monthly":
        md = entry.get("month_day", "")
        try:
            month, day = md.split("-")
            month, day = int(month), int(day)
        except (ValueError, AttributeError):
            return None
        return CronTrigger(month=month, day=day, hour=h, minute=m)
    return None


def _wrap(func, team_id: int):
    if asyncio.iscoroutinefunction(func):

        async def async_runner():
            set_team(team_id)
            return await func()

        return async_runner

    def runner():
        set_team(team_id)
        return func()

    return runner


def _add_jobs(prefix: str, entries: list[dict], func, team_id: int) -> None:
    wrapped = _wrap(func, team_id)
    for i, entry in enumerate(entries):
        trigger = _build_trigger(entry)
        if trigger is None:
            continue
        job_id = f"{prefix}_{i}_{entry.get('type')}_{entry.get('time', '')}"
        if entry.get("type") == "weekly":
            days_of_week = entry.get("days_of_week")
            if isinstance(days_of_week, list):
                hour, minute = entry.get("time", "00:00").split(":")
                for dow in days_of_week:
                    day_job_id = f"{job_id}_{dow}"
                    day_trigger = CronTrigger(
                        day_of_week=dow, hour=int(hour), minute=int(minute)
                    )
                    scheduler.add_job(
                        wrapped, day_trigger, id=day_job_id, replace_existing=True
                    )
                continue
            job_id += f"_{entry.get('day_of_week')}"
        elif entry.get("type") == "monthly":
            job_id += f"_{entry.get('month_day')}"
        scheduler.add_job(wrapped, trigger, id=job_id, replace_existing=True)


def _build_all_jobs() -> int:
    count = 0
    for team in list_teams():
        if not team.get("enabled", True):
            continue
        team_id = int(team["id"])
        code = team["code"]
        set_team(team_id)
        settings = get_settings()
        _add_jobs(
            f"{code}:daily_report", settings["report_schedules"], push_report, team_id
        )
        _add_jobs(
            f"{code}:overdue_reminder",
            settings["reminder_schedules"],
            push_overdue_reminder,
            team_id,
        )
        _add_jobs(
            f"{code}:statistics_report",
            settings["statistics_schedules"],
            push_statistics,
            team_id,
        )
        count += 1
    _build_recurring_jobs()
    return count


def _build_recurring_jobs() -> None:
    """周期工作模块（明细表模式）的独立 job：明细表每日凌晨自愈重建。

    记录反馈与设置变更均即时重建明细表，此 job 仅作为兜底
    （如文件被误删/手动修改后自动恢复），不影响团队推送 job。
    """

    def _rebuild_guarded() -> None:
        try:
            from bot.recurring import rebuild_workbook

            rebuild_workbook()
        except Exception:
            logger.exception("recurring workbook rebuild failed")

    scheduler.add_job(
        _rebuild_guarded,
        "cron",
        hour=3,
        minute=30,
        id="recurring:workbook_rebuild",
        replace_existing=True,
    )


def start_scheduler() -> None:
    teams = _build_all_jobs()
    scheduler.start()
    logger.info("scheduler started for %s teams", teams)


def reload_scheduler() -> None:
    for job in scheduler.get_jobs():
        job.remove()
    teams = _build_all_jobs()
    logger.info("scheduler reloaded for %s teams", teams)


def pause_scheduler() -> bool:
    """暂停所有定时任务"""
    try:
        scheduler.pause()
        logger.info("scheduler paused")
        return True
    except Exception as e:
        logger.error(f"Failed to pause scheduler: {e}")
        return False


def resume_scheduler() -> bool:
    """恢复所有定时任务"""
    try:
        scheduler.resume()
        logger.info("scheduler resumed")
        return True
    except Exception as e:
        logger.error(f"Failed to resume scheduler: {e}")
        return False


def is_scheduler_paused() -> bool:
    """检查调度器是否暂停"""
    try:
        # STATE_STOPPED = 0, STATE_RUNNING = 1, STATE_PAUSED = 2
        return scheduler.state == 2
    except Exception as e:
        logger.error(f"Failed to get scheduler state: {e}")
        return False


def shutdown_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)