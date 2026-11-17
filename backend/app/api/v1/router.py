from fastapi import APIRouter

from app.api.v1.endpoints import (
    ai,
    alerts,
    assistant,
    audit,
    auth,
    departments,
    health,
    imports,
    items,
    lifecycle,
    maintenance,
    photos,
    reference,
    reports,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(departments.router)
api_router.include_router(reference.router)
api_router.include_router(items.router)
api_router.include_router(lifecycle.router)
api_router.include_router(photos.router)
api_router.include_router(ai.router)
api_router.include_router(reports.router)
api_router.include_router(alerts.router)
api_router.include_router(imports.router)
api_router.include_router(assistant.router)
api_router.include_router(audit.router)
api_router.include_router(maintenance.router)
