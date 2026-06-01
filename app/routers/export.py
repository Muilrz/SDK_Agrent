from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.markdown_exporter import render_html, render_markdown, save_word
from app.services.storage import load_metadata, outputs_dir

router = APIRouter()


@router.get("/{project_id}/export/markdown")
def export_markdown(project_id: str) -> FileResponse:
    metadata = _load_completed(project_id)
    output_path = outputs_dir(project_id) / "sdk-analysis.md"
    output_path.write_text(render_markdown(metadata.analysis or {}), encoding="utf-8")
    return FileResponse(output_path, filename=output_path.name, media_type="text/markdown")


@router.get("/{project_id}/export/html")
def export_html(project_id: str) -> FileResponse:
    metadata = _load_completed(project_id)
    output_path = outputs_dir(project_id) / "sdk-analysis.html"
    output_path.write_text(render_html(metadata.analysis or {}), encoding="utf-8")
    return FileResponse(output_path, filename=output_path.name, media_type="text/html")


@router.get("/{project_id}/export/word")
def export_word(project_id: str) -> FileResponse:
    metadata = _load_completed(project_id)
    output_path = outputs_dir(project_id) / "sdk-analysis.docx"
    save_word(metadata.analysis or {}, output_path)
    return FileResponse(
        output_path,
        filename=output_path.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def _load_completed(project_id: str):
    try:
        metadata = load_metadata(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not metadata.analysis:
        raise HTTPException(status_code=400, detail="Project has no analysis yet.")
    return metadata

