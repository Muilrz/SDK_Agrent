from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from app.schemas import ProjectMetadata, UploadedFileInfo
from app.services.file_detector import detect_content_type
from app.services.storage import create_project_id, save_metadata, uploads_dir
from app.services.tasks import start_processing_task

router = APIRouter()


@router.post("/upload")
async def upload_project(
    files: list[UploadFile] = File(...),
    analyze: bool = Query(default=True),
) -> ProjectMetadata:
    project_id = create_project_id()
    metadata = ProjectMetadata(project_id=project_id, status="uploaded")

    try:
        upload_root = uploads_dir(project_id)
        for upload in files:
            target = _safe_upload_path(upload_root, upload.filename or "uploaded_file")
            content = await upload.read()
            target.write_bytes(content)

            content_type = detect_content_type(target, upload.content_type)
            metadata.uploaded_files.append(
                UploadedFileInfo(
                    file_name=upload.filename or target.name,
                    stored_path=str(target),
                    content_type=content_type,
                    size=len(content),
                )
            )

        save_metadata(metadata)

        start_processing_task(project_id, analyze=analyze)
        return metadata
    except Exception as exc:
        metadata.status = "failed"
        metadata.error = str(exc)
        save_metadata(metadata)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def _safe_upload_path(root: Path, filename: str) -> Path:
    clean_name = Path(filename).name
    target = root / clean_name
    if not target.exists():
        return target

    stem = target.stem
    suffix = target.suffix
    index = 2
    while True:
        candidate = root / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1
