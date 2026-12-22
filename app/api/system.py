from fastapi import APIRouter


router = APIRouter(tags=["系统"])


@router.get("/health", summary="服务健康检查")
def health() -> dict:
    return {"status": "ok", "service": "medical-harness-agent"}
