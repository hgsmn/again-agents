"""`/api/me` and `/api/teams` (SPEC §5.1, §5.2)."""

from __future__ import annotations

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.api.errors import ERROR_RESPONSES, conflict, forbidden
from app.api.schemas import MeOut, TeamCreate, TeamOut, TeamSummary
from app.auth.dependencies import CurrentUserDep
from app.db.models import Team
from app.domain.projects import AlreadyExists, create_team
from app.domain.visibility import visible_teams_clause

router = APIRouter(tags=["identity"], responses=ERROR_RESPONSES)


@router.get("/me", response_model=MeOut, operation_id="getMe")
async def get_me(user: CurrentUserDep, session: SessionDep) -> MeOut:
    teams = (
        await session.scalars(select(Team).where(visible_teams_clause(user)).order_by(Team.slug))
    ).all()
    return MeOut(
        sub=user.sub,
        name=user.name,
        groups=sorted(user.groups),
        is_platform_admin=user.is_platform_admin,
        teams=[TeamSummary.model_validate(t) for t in teams],
    )


@router.get("/teams", response_model=list[TeamOut], operation_id="listTeams", tags=["teams"])
async def list_teams(user: CurrentUserDep, session: SessionDep) -> list[Team]:
    query = select(Team).where(visible_teams_clause(user)).order_by(Team.slug)
    return list((await session.scalars(query)).all())


@router.post(
    "/teams",
    response_model=TeamOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="createTeam",
    tags=["teams"],
)
async def post_team(body: TeamCreate, user: CurrentUserDep, session: SessionDep) -> Team:
    if not user.is_platform_admin:
        raise forbidden("platform admin only")
    try:
        team = await create_team(
            session, slug=body.slug, name=body.name, oidc_group=body.oidc_group
        )
    except AlreadyExists as exc:
        raise conflict(str(exc)) from exc
    await session.commit()
    return team
