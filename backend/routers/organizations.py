from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.entities import Organization
from models.schemas import OrganizationOut

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("/", response_model=list[OrganizationOut])
async def list_organizations(
    industry: str | None = Query(default=None),
    llc_only: bool = Query(default=False, description="Return only LLC/shell corps"),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Organization)
    if industry:
        stmt = stmt.where(Organization.industry == industry)
    if llc_only:
        stmt = stmt.where(Organization.is_llc == True)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{org_id}", response_model=OrganizationOut)
async def get_organization(org_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Organization).where(Organization.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org
