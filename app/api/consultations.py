import json
import logging
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.schemas import ChatRequest, ConsultationResponse
from app.services.consultation_service import (
    ConsultationError,
    collect_consultation,
    stream_consultation,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/consultations", tags=["AI 问诊"])


def encode_sse(event: dict[str, Any]) -> str:
    payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event['type']}\ndata: {payload}\n\n"


def _event_stream(
    question: str,
    doctor_id: str | None = None,
    patient_id: str | None = None,
    thread_id: str | None = None,
) -> Iterator[str]:
    try:
        for event in stream_consultation(
            question,
            doctor_id=doctor_id or None,
            patient_id=patient_id or None,
            thread_id=thread_id or None,
        ):
            yield encode_sse(event)
    except GeneratorExit:
        raise
    except Exception:
        logger.exception("SSE stream failed unexpectedly")
        yield encode_sse(
            {
                "type": "error",
                "code": "stream_failed",
                "message": "输出连接意外中断，请重试。",
            }
        )


@router.post(
    "",
    response_model=ConsultationResponse,
    summary="生成诊断建议草案（一次性返回）",
)
def create_consultation(req: ChatRequest) -> dict:
    try:
        return collect_consultation(
            req.question,
            doctor_id=req.doctor_id or None,
            patient_id=req.patient_id or None,
            thread_id=req.thread_id or None,
        )
    except ConsultationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post(
    "/stream",
    summary="生成诊断建议草案（SSE 流式返回）",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": "增量事件流，事件类型见接口说明",
        }
    },
)
def create_consultation_stream(req: ChatRequest) -> StreamingResponse:
    """SSE 事件：workflow / thread / status / delta / reset / tool_start / tool_end / step_activity / evaluation / done / error。"""
    return StreamingResponse(
        _event_stream(
            req.question,
            doctor_id=req.doctor_id,
            patient_id=req.patient_id,
            thread_id=req.thread_id,
        ),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
