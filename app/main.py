import os
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import api_router
from app.api.legacy import router as legacy_router
from app.config import FRONTEND_DIST_DIR
from app.services.deployment_bootstrap import ensure_demo_database_if_needed
from app.services.workflow_repository import ensure_workflow_schema

# Some Windows machines map .js to text/plain in the registry, which prevents
# browsers from executing Vite's module scripts. Register the frontend MIME types
# explicitly before StaticFiles inspects them.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_demo_database_if_needed()
    ensure_workflow_schema()
    yield


app = FastAPI(
    title="Medical Harness Agent",
    description="临床辅助工作台 API：患者检索、指南增强问诊、诊断草案审核与病历写入。",
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")
app.include_router(legacy_router)

assets_dir = FRONTEND_DIST_DIR / "assets"
if assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}

@app.get("/", include_in_schema=False)
def frontend_index():
    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        return JSONResponse(
            status_code=503,
            content={
                "message": "前端尚未构建，请在 frontend 目录运行 npm install && npm run build",
                "docs": "/api/docs",
            },
        )
    return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    icon_file = FRONTEND_DIST_DIR / "favicon.svg"
    if not icon_file.is_file():
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return FileResponse(icon_file)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )
