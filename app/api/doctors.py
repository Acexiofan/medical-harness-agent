from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from app.services.workflow_repository import (
    get_doctor_notification_counts,
    get_doctor,
    list_doctor_notifications,
    list_doctors,
    mark_doctor_notification_read,
    mark_doctor_notifications_read,
)


router = APIRouter(prefix="/doctors", tags=["医生与通知"])


@router.get("", summary="获取医生目录")
def doctors() -> dict:
    return {"doctors": list_doctors()}


@router.get("/{doctor_id}/notifications", summary="获取医生站内消息")
def doctor_notifications(
    doctor_id: str,
    status: Literal["all", "unread", "read"] = "all",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    if get_doctor(doctor_id) is None:
        raise HTTPException(status_code=404, detail="医生不存在")
    return list_doctor_notifications(doctor_id, status=status, page=page, page_size=page_size)


@router.post("/{doctor_id}/notifications/read", summary="将医生站内消息标记为已读")
def read_doctor_notifications(doctor_id: str) -> dict:
    if get_doctor(doctor_id) is None:
        raise HTTPException(status_code=404, detail="医生不存在")
    updated = mark_doctor_notifications_read(doctor_id)
    counts = get_doctor_notification_counts(doctor_id)
    return {"doctor_id": doctor_id, "updated": updated, **counts}


@router.post(
    "/{doctor_id}/notifications/{notification_id}/read",
    summary="将单条站内消息标记为已查阅",
)
def read_doctor_notification(doctor_id: str, notification_id: int) -> dict:
    if get_doctor(doctor_id) is None:
        raise HTTPException(status_code=404, detail="医生不存在")
    updated = mark_doctor_notification_read(doctor_id, notification_id)
    counts = get_doctor_notification_counts(doctor_id)
    return {
        "doctor_id": doctor_id,
        "notification_id": notification_id,
        "updated": updated,
        **counts,
    }
