import logging
from functools import lru_cache
from typing import Any

from app.plugins.diagnosis_writer import DiagnosisWriterPlugin
from app.services.medical_repository import get_patient
from app.services.notification_service import finalize_review_notifications
from app.services.workflow_repository import (
    claim_review_task,
    finish_review_task,
    get_doctor,
    now_text,
    release_review_task,
)

logger = logging.getLogger(__name__)


class PatientNotFoundError(LookupError):
    """Raised when a confirmed record targets an unknown patient."""


class ReviewTaskNotFoundError(LookupError):
    """Raised when a review task id does not exist."""


class ReviewTaskBlockedError(RuntimeError):
    """Raised when safety boundaries forbid writing a task to the EHR."""


class ReviewTaskConflictError(RuntimeError):
    """Raised when a task was already written or is being processed."""


class DoctorNotFoundError(LookupError):
    """Raised when the current doctor is not in the directory."""


@lru_cache(maxsize=1)
def _get_writer() -> DiagnosisWriterPlugin:
    return DiagnosisWriterPlugin()


def confirm_diagnosis_record(
    *,
    task_id: str,
    diagnosis_advice: str,
    confirmed: bool,
    doctor_id: str,
    notify_email: bool = False,
    notify_in_app: bool = False,
) -> dict[str, Any]:
    """Complete a human review task, then persist EHR and notification audit rows.

    The canonical API cannot write a diagnosis without a server-side review task.
    Eligibility (verified patient + knowledge evidence + evaluation pass) and the
    final advice text are checked here again; the frontend is never trusted.
    """
    if not confirmed:
        return {
            "status": "cancelled",
            "message": "人工未确认，已取消写入病历",
            "task_id": task_id,
        }

    doctor = get_doctor(doctor_id)
    if doctor is None:
        raise DoctorNotFoundError("当前医生不存在，请重新选择当前医生")

    task, claim_error = claim_review_task(task_id)
    if claim_error == "not_found":
        raise ReviewTaskNotFoundError("审核任务不存在或已失效，请重新生成草案")
    if claim_error == "blocked":
        reason = "；".join((task or {}).get("evidence", {}).get("issues") or ["证据不足"])
        raise ReviewTaskBlockedError(f"安全边界已阻止写入电子病历：{reason}")
    if claim_error == "already_written":
        raise ReviewTaskConflictError("该审核任务已写入电子病历，请勿重复提交")
    if claim_error in {"in_progress", "not_reviewable"}:
        raise ReviewTaskConflictError("该审核任务正在处理或当前状态不可写入，请刷新后重试")
    if task is None:
        raise ReviewTaskNotFoundError("审核任务不存在或已失效，请重新生成草案")

    patient = get_patient(task["patient_id"] or "")
    if patient is None:
        release_review_task(task_id)
        raise PatientNotFoundError(f"未找到患者 {task['patient_id']}，无法写入诊断建议")

    try:
        result = _get_writer().execute(
            patient_id=patient["patient_id"],
            diagnosis_advice=diagnosis_advice,
            confirmed_by=doctor["name"],
        )
        if result.get("status") != "success":
            raise RuntimeError(result.get("message") or "诊断建议写入失败")
    except Exception:
        release_review_task(task_id)
        raise

    finish_review_task(task_id, result.get("record_id"), final_answer=diagnosis_advice)
    try:
        outcomes = finalize_review_notifications(
            task=task,
            doctor=doctor,
            patient=patient,
            advice=diagnosis_advice,
            writer_result=result,
            notify_email=notify_email,
            notify_in_app=notify_in_app,
        )
    except Exception:
        # EHR persistence succeeded and must not be rolled back by a notification
        # subsystem error. Surface the failure explicitly to the reviewing doctor.
        logger.exception("Notification delivery failed after EHR write for task %s", task_id)
        outcomes = [
            {
                "channel": "email",
                "requested": notify_email,
                "status": "failed" if notify_email else "not_requested",
                "recipient": doctor.get("email"),
                "message": "通知子系统异常，邮件状态未知，请稍后在通知记录中核查"
                if notify_email
                else "未选择邮箱通知",
            },
            {
                "channel": "in_app",
                "requested": notify_in_app,
                "status": "failed" if notify_in_app else "not_requested",
                "recipient": doctor["id"],
                "message": "通知子系统异常，站内消息未送达"
                if notify_in_app
                else "未选择站内消息通知",
            },
        ]
    completed_at = now_text()
    notify_warning = any(
        item["requested"] and item["status"] not in {"sent", "not_requested"}
        for item in outcomes
    )
    return {
        "status": "confirmed_and_saved",
        "task_id": task_id,
        "task_status": "completed",
        "patient_id": patient["patient_id"],
        "patient": patient,
        "reviewer": doctor["name"],
        "doctor": doctor,
        "writer_result": result,
        "notifications": outcomes,
        "completed_at": completed_at,
        "workflow": {
            "ehr_write": "done",
            "notify": "warning" if notify_warning else "done",
        },
    }
