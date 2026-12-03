"""当前请求/任务的团队上下文。"""

from __future__ import annotations

import contextvars

_current_team: contextvars.ContextVar[int] = contextvars.ContextVar("team_id", default=1)


def set_team(team_id: int) -> None:
    try:
        _current_team.set(int(team_id or 1))
    except (TypeError, ValueError):
        _current_team.set(1)


def get_team() -> int:
    try:
        return int(_current_team.get() or 1)
    except (TypeError, ValueError):
        return 1