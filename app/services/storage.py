import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import settings
from app.schemas import ProjectMetadata, ProjectSummary


def storage_root() -> Path:
    return Path(settings.storage_dir)


def ensure_storage_dirs() -> None:
    storage_root().mkdir(parents=True, exist_ok=True)
    (storage_root() / "projects").mkdir(parents=True, exist_ok=True)


def create_project_id() -> str:
    return uuid.uuid4().hex


def project_dir(project_id: str) -> Path:
    return storage_root() / "projects" / project_id


def uploads_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def outputs_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "outputs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def processed_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "processed"
    path.mkdir(parents=True, exist_ok=True)
    return path


def metadata_path(project_id: str) -> Path:
    return project_dir(project_id) / "metadata.json"


def save_metadata(metadata: ProjectMetadata) -> None:
    project_dir(metadata.project_id).mkdir(parents=True, exist_ok=True)
    metadata.updated_at = datetime.now(timezone.utc).isoformat()
    metadata_path(metadata.project_id).write_text(
        metadata.model_dump_json(indent=2),
        encoding="utf-8",
    )


def load_metadata(project_id: str) -> ProjectMetadata:
    path = metadata_path(project_id)
    if not path.exists():
        raise FileNotFoundError(f"Project not found: {project_id}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    file_timestamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    is_legacy = "created_at" not in raw or "updated_at" not in raw
    raw.setdefault("created_at", file_timestamp)
    raw.setdefault("updated_at", file_timestamp)

    # Tasks run in process-local threads. An active status left on disk cannot
    # be trusted forever after a restart or interrupted network call.
    if raw.get("status") in {"uploaded", "extracting", "analyzing"} and (is_legacy or _is_stale_active_metadata(raw)):
        raw["status"] = "failed"
        raw["error"] = raw.get("error") or "历史处理任务已中断，请重新上传资料或重新分析。"
        raw["progress"] = {
            "stage": "failed",
            "message": raw["error"],
            "current": 0,
            "total": 0,
        }

    return ProjectMetadata.model_validate(raw)


def _is_stale_active_metadata(raw: dict) -> bool:
    updated_at = raw.get("updated_at")
    if not updated_at:
        return True
    try:
        updated = datetime.fromisoformat(str(updated_at).replace("Z", "+00:00"))
    except ValueError:
        return True
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - updated > timedelta(minutes=30)


def list_project_summaries() -> list[ProjectSummary]:
    projects_root = storage_root() / "projects"
    if not projects_root.exists():
        return []

    summaries: list[ProjectSummary] = []
    for path in projects_root.iterdir():
        if not path.is_dir() or not (path / "metadata.json").exists():
            continue
        try:
            metadata = load_metadata(path.name)
        except Exception:
            continue
        summaries.append(
            ProjectSummary(
                project_id=metadata.project_id,
                status=metadata.status,
                sdk_name=(metadata.analysis or {}).get("sdk_name") if metadata.analysis else None,
                file_names=[file.file_name for file in metadata.uploaded_files],
                file_count=len(metadata.uploaded_files),
                chunk_count=len(metadata.extracted_chunks),
                created_at=metadata.created_at,
                updated_at=metadata.updated_at,
                error=metadata.error,
            )
        )

    return sorted(summaries, key=lambda item: item.updated_at, reverse=True)
