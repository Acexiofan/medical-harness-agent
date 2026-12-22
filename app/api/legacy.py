"""Backward-compatible aliases for the original unprefixed API paths."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from typing import Annotated

from app.api.consultations import _event_stream
from app.api.dependencies import clean_required
from app.api.schemas import ChatRequest, ConfirmDiagnosisRequest
from app.services.consultation_service import ConsultationError, collect_consultation
from app.services.diagnosis_service import (
    DoctorNotFoundError,
    PatientNotFoundError,
    ReviewTaskBlockedError,
    ReviewTaskConflictError,
    ReviewTaskNotFoundError,
    confirm_diagnosis_record,
)
from app.services.medical_repository import (
    list_patient_diagnoses,
    search_diagnosis_records,
    search_patients,
)


router = APIRouter(include_in_schema=False)


def _keyword(keyword: str) -> str:
    return clean_required(keyword, "检索关键词", 100)


@router.get("/patients/search")
def legacy_search_patients(keyword: Annotated[str, Query(...)]) -> dict:
    keyword = _keyword(keyword)
    return {"keyword": keyword, "results": search_patients(keyword)}


@router.get("/patients/diagnoses/search")
def legacy_search_diagnoses(keyword: Annotated[str, Query(...)]) -> dict:
    keyword = _keyword(keyword)
    return {"keyword": keyword, "records": search_diagnosis_records(keyword)}


@router.get("/patients/{patient_id}/diagnoses")
def legacy_patient_diagnoses(patient_id: str) -> dict:
    patient_id = clean_required(patient_id, "患者 ID", 64)
    return {"patient_id": patient_id, "records": list_patient_diagnoses(patient_id)}


@router.post("/chat")
def legacy_chat(req: ChatRequest) -> dict:
    try:
        return collect_consultation(
            req.question,
            doctor_id=req.doctor_id or None,
            patient_id=req.patient_id or None,
            thread_id=req.thread_id or None,
        )
    except ConsultationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/chat/stream")
def legacy_chat_stream(req: ChatRequest) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(
            req.question,
            doctor_id=req.doctor_id,
            patient_id=req.patient_id,
            thread_id=req.thread_id,
        ),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/confirm_diagnosis")
def legacy_confirm_diagnosis(req: ConfirmDiagnosisRequest) -> dict:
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
