import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.dispatch import push_overdue_reminder, push_report, push_statistics
from bot.settings import get_settings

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
        # Support new days_of_week array format
        days_of_week = entry.get("days_of_week")
        if isinstance(days_of_week, list) and len(days_of_week) > 0:
            # Return a trigger for the first day (actual jobs created in _add_jobs)
            dow = days_of_week[0]
            if isinstance(dow, int) and 0 <= dow <= 6:
                return CronTrigger(day_of_week=dow, hour=h, minute=m)
        # Backward compatibility: support legacy day_of_week single value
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


def _add_jobs(prefix: str, entries: list[dict], func) -> None:
    for i, entry in enumerate(entries):
        trigger = _build_trigger(entry)
        if trigger is None:
            continue
        job_id = f"{prefix}_{i}_{entry.get('type')}_{entry.get('time', '')}"
        if entry.get("type") == "weekly":
            # Support new days_of_week array format
            days_of_week = entry.get("days_of_week")
            if isinstance(days_of_week, list):
                # Create one job for each day
                for dow in days_of_week:
                    day_job_id = f"{job_id}_{dow}"
                    day_trigger = CronTrigger(day_of_week=dow, hour=int(entry.get("time", "00:00").split(":")[0]), minute=int(entry.get("time", "00:00").split(":")[1]))
                    scheduler.add_job(func, day_trigger, id=day_job_id, replace_existing=True)
                continue
            # Backward compatibility: support legacy day_of_week single value
            job_id += f"_{entry.get('day_of_week')}"
        elif entry.get("type") == "monthly":
            job_id += f"_{entry.get('month_day')}"
        scheduler.add_job(func, trigger, id=job_id, replace_existing=True)


def start_scheduler() -> None:
    settings = get_settings()
    _add_jobs("daily_report", settings["report_schedules"], push_report)
    _add_jobs("overdue_reminder", settings["reminder_schedules"], push_overdue_reminder)
    _add_jobs("statistics_report", settings["statistics_schedules"], push_statistics)
    
    scheduler.start()
    logger.info(
        "scheduler started: report schedules %s, reminder schedules %s, statistics schedules %s",
        settings["report_schedules"],
        settings["reminder_schedules"],
        settings["statistics_schedules"],
    )


def reload_scheduler() -> None:
    for job in scheduler.get_jobs():
        job.remove()
    settings = get_settings()
    _add_jobs("daily_report", settings["report_schedules"], push_report)
    _add_jobs("overdue_reminder", settings["reminder_schedules"], push_overdue_reminder)
    _add_jobs("statistics_report", settings["statistics_schedules"], push_statistics)
    
    logger.info(
        "scheduler reloaded: report schedules %s, reminder schedules %s, statistics schedules %s",
        settings["report_schedules"],
        settings["reminder_schedules"],
        settings["statistics_schedules"],
    )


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
