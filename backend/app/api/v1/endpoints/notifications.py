"""Notifications: each user's inbox, and the devices that also get a push.

Every notification is in the inbox (`GET /notifications`): that is what the
bell shows and what a client without push can poll. A device registered with
`POST /push/subscriptions` is sent the same thing as a push message.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, run_service
from app.core.config import get_settings
from app.core.permissions import Permission, has_permission
from app.models import Notification, PushSubscription, User
from app.models.enums import NotificationKind
from app.schemas.common import Page
from app.schemas.notifications import (
    NotificationRead,
    NotificationSummary,
    PushConfig,
    PushSubscriptionCreate,
    PushSubscriptionRead,
    TestNotificationRequest,
    TestNotificationResult,
)
from app.services import notifications as notification_service

router = APIRouter(tags=["notifications"])


# --- the inbox --------------------------------------------------------------------------


@router.get("/notifications", summary="List my notifications")
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    unread: Annotated[bool, Query(description="Only the ones not read yet")] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[NotificationRead]:
    """Newest first. Only ever the caller's own."""
    query = select(Notification).where(Notification.user_id == user.id)
    if unread:
        query = query.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/notifications/summary", summary="Unread notification count for the badge")
def get_notification_summary(user: CurrentUser, db: DbSession) -> NotificationSummary:
    return NotificationSummary(unread=notification_service.unread_count(db, user))


@router.post("/notifications/read-all", summary="Mark all my notifications as read")
def mark_all_notifications_read(user: CurrentUser, db: DbSession) -> NotificationSummary:
    notification_service.mark_all_read(db, user)
    db.commit()
    return NotificationSummary(unread=0)


# Anyone can receive this one, so it is in both languages: Urdu first.
TEST_TITLE = "آزمائشی پیغام / Test notification"
TEST_BODY_SELF = (
    "اگر آپ یہ پڑھ سکتے ہیں تو اس فون پر پیغام آ رہے ہیں۔ / "
    "If you can read this, notifications reach this device."
)
TEST_BODY_OTHER = (
    "ایڈمن نے یہ دیکھنے کے لیے بھیجا ہے کہ پیغام آپ تک پہنچتے ہیں۔ / "
    "Sent by an administrator to check that notifications reach you."
)


@router.post("/notifications/test", summary="Send a test notification")
def send_test_notification(
    body: TestNotificationRequest, user: CurrentUser, db: DbSession
) -> TestNotificationResult:
    """Checks that notifications arrive: saves one to the user's inbox and
    pushes it to every device they have registered. Without `user_id` it goes
    to the caller; sending one to somebody else needs `notifications:test`.
    The wording is fixed and names nobody - this is not a way to message
    people, and a push message leaves the building."""
    target = user
    if body.user_id is not None and body.user_id != user.id:
        if not has_permission(user, Permission.NOTIFICATIONS_TEST):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail=f"Missing permission: {Permission.NOTIFICATIONS_TEST}",
            )
        found = db.get(User, body.user_id)
        if found is None or not found.is_active:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
        target = found
    text = TEST_BODY_SELF if target.id == user.id else TEST_BODY_OTHER
    rows, report = notification_service.send(
        db,
        [target.id],
        kind=NotificationKind.TEST,
        title=TEST_TITLE,
        body=text,
        url="/notifications",
    )
    return TestNotificationResult(
        notification=NotificationRead.model_validate(rows[0]),
        push_enabled=get_settings().push_enabled,
        devices=report.devices,
        delivered=report.delivered,
        failed=report.failed,
        removed=report.removed,
    )


@router.post("/notifications/{notification_id}/read", summary="Mark a notification as read")
def mark_notification_read(
    notification_id: int, user: CurrentUser, db: DbSession
) -> NotificationRead:
    notification = db.get(Notification, notification_id)
    # Somebody else's notification does not exist as far as the caller can tell.
    if notification is None or notification.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Notification not found")
    if notification.read_at is None:
        notification.read_at = func.now()
        db.commit()
        db.refresh(notification)
    return NotificationRead.model_validate(notification)


# --- devices ----------------------------------------------------------------------------


@router.get("/push/config", summary="Push settings a client needs to register a device")
def get_push_config(_: CurrentUser) -> PushConfig:
    settings = get_settings()
    return PushConfig(
        enabled=settings.push_enabled,
        vapid_public_key=settings.vapid_public_key if settings.push_enabled else None,
    )


@router.get("/push/subscriptions", summary="List my devices that receive push notifications")
def list_push_subscriptions(user: CurrentUser, db: DbSession) -> list[PushSubscriptionRead]:
    """Newest first. A user has at most a handful, so this list is not paged."""
    return db.scalars(
        select(PushSubscription)
        .where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.id.desc())
    ).all()


@router.post(
    "/push/subscriptions",
    summary="Register this device for push notifications",
    status_code=status.HTTP_201_CREATED,
)
def create_push_subscription(
    body: PushSubscriptionCreate, user: CurrentUser, db: DbSession
) -> PushSubscriptionRead:
    """Safe to repeat: registering a device that is already known updates it
    and answers with the same `id`. A device belongs to one user - whoever
    registered it last - so call this after every sign-in on a device that has
    permission, and `DELETE` the subscription on sign-out."""
    subscription, _ = run_service(
        lambda: notification_service.subscribe(
            db,
            user,
            channel=body.channel,
            endpoint=body.endpoint,
            p256dh=body.keys.p256dh,
            auth=body.keys.auth,
            device_label=body.device_label,
        )
    )
    db.commit()
    return PushSubscriptionRead.model_validate(subscription)


@router.delete(
    "/push/subscriptions/{subscription_id}",
    summary="Stop push notifications on one of my devices",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_push_subscription(subscription_id: int, user: CurrentUser, db: DbSession) -> None:
    """The device stops receiving push messages; notifications still show in
    the app. Subscriptions that expire on their own are removed automatically."""
    subscription = db.get(PushSubscription, subscription_id)
    if subscription is None or subscription.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Device not found")
    db.delete(subscription)
    db.commit()
