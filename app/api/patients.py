from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import KeywordQuery, clean_required
from app.api.pagination import paginate
from app.services.medical_repository import (
    list_patient_diagnoses,
    search_patients,
)


router = APIRouter(prefix="/patients", tags=["患者"])


@router.get("/search", summary="检索患者")
def search_patient(
    keyword: KeywordQuery,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    """支持患者 ID、住院号、姓名或科室的模糊检索。"""
    paged = paginate(search_patients(keyword), page, page_size)
    return {
        "keyword": keyword,
        "results": paged.pop("items"),
        **paged,
    }


@router.get("/{patient_id}/diagnoses", summary="查询患者已确认的诊断记录")
def patient_diagnoses(
    patient_id: str,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    patient_id = clean_required(patient_id, "患者 ID", 64)
    paged = paginate(list_patient_diagnoses(patient_id), page, page_size)
    return {
        "patient_id": patient_id,
        "records": paged.pop("items"),
        **paged,
    }
