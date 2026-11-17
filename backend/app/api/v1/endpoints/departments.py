from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.org import Department
from app.schemas.user import DepartmentRead

router = APIRouter(prefix="/departments", tags=["departments"])


@router.get("", summary="List departments")
def list_departments(
    _: CurrentUser, db: DbSession, include_inactive: bool = False
) -> list[DepartmentRead]:
    query = select(Department).order_by(Department.name)
    if not include_inactive:
        query = query.where(Department.is_active)
    return db.scalars(query).all()
