from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.routers import export, projects, upload
from app.services.storage import ensure_storage_dirs


app = FastAPI(title="SDK Doc Assistant API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.on_event("startup")
def startup() -> None:
    ensure_storage_dirs()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return (static_dir / "index.html").read_text(encoding="utf-8")


app.include_router(upload.router, prefix="/api/projects", tags=["projects"])
app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
app.include_router(export.router, prefix="/api/projects", tags=["export"])
