import json
import uuid
from datetime import datetime, timezone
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
    return ProjectMetadata.model_validate(json.loads(path.read_text(encoding="utf-8")))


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
