"""团队管理：查询、按编码取团队、创建与更新。"""

from __future__ import annotations

from sqlalchemy import select

from database import SessionLocal
from models import Team

DEFAULT_CODE = "default"


def list_teams() -> list[dict]:
    with SessionLocal() as session:
        teams = session.scalars(select(Team).order_by(Team.id)).all()
        return [
            {
                "id": team.id,
                "code": team.code,
                "name": team.name,
                "approver": team.approver,
                "enabled": bool(team.enabled),
            }
            for team in teams
        ]


def get_team_by_code(code: str) -> dict | None:
    name = (code or "").strip()
    with SessionLocal() as session:
        team = session.scalar(select(Team).where(Team.code == name))
        if team is None:
            return None
        return {
            "id": team.id,
            "code": team.code,
            "name": team.name,
            "approver": team.approver,
            "enabled": bool(team.enabled),
        }


def get_team_id_by_code(code: str) -> int:
    team = get_team_by_code(code)
    if team:
        return int(team["id"])
    with SessionLocal() as session:
        default = session.scalar(select(Team).where(Team.code == DEFAULT_CODE))
        return int(default.id) if default else 1


def default_team_id() -> int:
    return get_team_id_by_code(DEFAULT_CODE)


def create_team(code: str, name: str, approver: str = "") -> dict:
    code = (code or "").strip()
    if not code:
        raise ValueError("缺少团队编码")
    if get_team_by_code(code):
        raise ValueError(f"团队编码已存在：{code}")
    with SessionLocal() as session:
        team = Team(
            code=code,
            name=(name or code).strip(),
            approver=(approver or "").strip(),
            enabled=1,
        )
        session.add(team)
        session.commit()
        return {
            "id": team.id,
            "code": team.code,
            "name": team.name,
            "approver": team.approver,
            "enabled": bool(team.enabled),
        }


def update_team(
    team_id: int,
    name: str | None = None,
    approver: str | None = None,
    enabled: bool | None = None,
) -> dict:
    with SessionLocal() as session:
        team = session.get(Team, team_id)
        if team is None:
            raise ValueError("团队不存在")
        if name is not None:
            team.name = name.strip()
        if approver is not None:
            team.approver = approver.strip()
        if enabled is not None:
            team.enabled = 1 if enabled else 0
        session.commit()
        return {
            "id": team.id,
            "code": team.code,
            "name": team.name,
            "approver": team.approver,
            "enabled": bool(team.enabled),
        }
def get_team_code(team_id: int) -> str:
    with SessionLocal() as session:
        team = session.get(Team, team_id)
        if team is not None and team.code:
            return team.code
    return "default"