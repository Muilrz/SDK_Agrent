from app.schemas import ProjectMetadata, ProjectProgress
from app.services.storage import save_metadata


def update_progress(
    metadata: ProjectMetadata,
    stage: str,
    message: str,
    current: int = 0,
    total: int = 0,
    *,
    status: str | None = None,
) -> None:
    if status:
        metadata.status = status
    metadata.progress = ProjectProgress(stage=stage, message=message, current=current, total=total)
    save_metadata(metadata)
