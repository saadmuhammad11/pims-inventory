from fastapi import APIRouter

from app.api.v1.endpoints import (
    ai,
    alerts,
    area_capture,
    area_checks,
    area_reports,
    area_review,
    assistant,
    audit,
    auth,
    condition_ratings,
    contracts,
    departments,
    health,
    imports,
    items,
    lifecycle,
    lists,
    maintenance,
    notifications,
    photos,
    pm,
    reference,
    reports,
    scan,
    tickets,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(departments.router)
api_router.include_router(reference.router)
api_router.include_router(lists.router)
api_router.include_router(items.router)
api_router.include_router(lifecycle.router)
api_router.include_router(photos.router)
api_router.include_router(scan.router)
api_router.include_router(ai.router)
api_router.include_router(reports.router)
api_router.include_router(alerts.router)
api_router.include_router(imports.router)
api_router.include_router(assistant.router)
api_router.include_router(audit.router)
api_router.include_router(maintenance.router)
api_router.include_router(pm.router)
api_router.include_router(contracts.router)
api_router.include_router(tickets.router)
api_router.include_router(condition_ratings.router)
api_router.include_router(notifications.router)
api_router.include_router(area_checks.router)
api_router.include_router(area_capture.router)
api_router.include_router(area_review.router)
api_router.include_router(area_reports.router)
