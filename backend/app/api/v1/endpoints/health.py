import structlog
from fastapi import APIRouter, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api.deps import DbSession
from app.core.config import get_settings
from app.schemas.health import HealthStatus, ReadinessStatus

router = APIRouter(prefix="/health", tags=["health"])
log = structlog.get_logger(__name__)


@router.get("", summary="Liveness probe")
def get_health() -> HealthStatus:
    """The API process is up. Does not touch the database."""
    return HealthStatus(service=get_settings().app_name, version=__version__)


@router.get(
    "/ready",
    summary="Readiness probe",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessStatus}},
)
def get_readiness(db: DbSession, response: Response) -> ReadinessStatus:
    """The API can serve requests: the database is reachable."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        log.exception("readiness_database_check_failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessStatus(status="unavailable", database="unavailable")
    return ReadinessStatus(status="ok", database="ok")
