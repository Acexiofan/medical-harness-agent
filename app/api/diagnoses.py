from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from app.api.dependencies import KeywordQuery
from app.api.pagination import paginate
from app.api.schemas import ConfirmDiagnosisRequest, ConfirmDiagnosisResponse
from app.services.diagnosis_service import (
    DoctorNotFoundError,
    PatientNotFoundError,
    ReviewTaskBlockedError,
    ReviewTaskConflictError,
    ReviewTaskNotFoundError,
    confirm_diagnosis_record,
)
from app.services.medical_repository import search_diagnosis_records
from app.services.workflow_repository import list_review_tasks


router = APIRouter(prefix="/diagnoses", tags=["诊断记录"])


@router.get("/tasks", summary="分页查询审核任务记录")
def review_task_history(
    doctor_id: Annotated[str | None, Query(max_length=64)] = None,
    status: Literal["all", "awaiting_review", "written", "blocked"] = "all",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 5,
) -> dict:
    """审核任务台账：包含等待审核、已写入与已阻断的任务，按时间倒序服务端分页。"""
    return list_review_tasks(
        doctor_id=doctor_id or None,
        status=status,
        page=page,
        page_size=page_size,
    )


@router.get("/search", summary="检索已确认的诊断记录")
def search_records(
    keyword: KeywordQuery,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    paged = paginate(search_diagnosis_records(keyword), page, page_size)
    return {
        "keyword": keyword,
        "records": paged.pop("items"),
        **paged,
    }


@router.post(
    "/confirm",
    response_model=ConfirmDiagnosisResponse,
    summary="人工确认并写入诊断建议",
)
def confirm_diagnosis(req: ConfirmDiagnosisRequest) -> dict:
    try:
        return confirm_diagnosis_record(
            task_id=req.task_id,
            diagnosis_advice=req.diagnosis_advice,
            confirmed=req.confirmed,
            doctor_id=req.doctor_id,
            notify_email=req.notify_email,
            notify_in_app=req.notify_in_app,
        )
    except (ReviewTaskNotFoundError, DoctorNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ReviewTaskBlockedError, ReviewTaskConflictError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PatientNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
