from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.entities import Representative
from models.schemas import RepresentativeOut, VoteOut

router = APIRouter(prefix="/members", tags=["members"])


@router.get("/", response_model=list[RepresentativeOut])
async def list_members(
    chamber: str | None = Query(default=None, description="House or Senate"),
    party: str | None = Query(default=None),
    state: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Representative)
    if chamber:
        stmt = stmt.where(Representative.chamber == chamber)
    if party:
        stmt = stmt.where(Representative.party == party)
    if state:
        stmt = stmt.where(Representative.state == state)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{member_id}", response_model=RepresentativeOut)
async def get_member(member_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Representative).where(Representative.id == member_id)
    )
    member = result.scalar_one_or_none()
    if not member:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Member not found")
    return member
