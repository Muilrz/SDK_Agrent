from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.schemas import AskRequest, AskResponse, ProjectMetadata, ProjectSummary
from app.services.qa import answer_project_question
from app.services.storage import list_project_summaries, load_metadata, processed_dir, save_metadata
from app.services.tasks import start_processing_task

router = APIRouter()


@router.get("")
def list_projects() -> list[ProjectSummary]:
    return list_project_summaries()


@router.get("/{project_id}")
def get_project(project_id: str) -> ProjectMetadata:
    try:
        return load_metadata(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{project_id}/processed/manifest")
def get_processed_manifest(project_id: str) -> FileResponse:
    path = processed_dir(project_id) / "manifest.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Processed manifest not found.")
    return FileResponse(path, filename="manifest.json", media_type="application/json")


@router.get("/{project_id}/processed/chunks")
def get_processed_chunks(project_id: str) -> FileResponse:
    path = processed_dir(project_id) / "chunks" / "chunks.jsonl"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Processed chunks not found.")
    return FileResponse(path, filename="chunks.jsonl", media_type="application/jsonl")


@router.get("/{project_id}/processed/rag-index")
def get_processed_rag_index(project_id: str) -> FileResponse:
    path = processed_dir(project_id) / "rag" / "index.jsonl"
    if not path.exists():
        raise HTTPException(status_code=404, detail="RAG index not found. Run analysis to build embeddings.")
    return FileResponse(path, filename="index.jsonl", media_type="application/jsonl")


@router.post("/{project_id}/ask")
def ask_project(project_id: str, request: AskRequest) -> AskResponse:
    try:
        metadata = load_metadata(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if metadata.status not in {"completed", "failed"} and not metadata.processed_manifest_path:
        raise HTTPException(status_code=409, detail="Project is still processing. Please ask after preprocessing completes.")

    root = processed_dir(project_id)
    if not (root / "chunks" / "chunks.jsonl").exists():
        raise HTTPException(status_code=404, detail="Processed chunks not found. Upload and preprocess materials first.")

    try:
        return answer_project_question(project_id, root, request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/{project_id}/analyze")
def analyze_project(project_id: str) -> ProjectMetadata:
    try:
        metadata = load_metadata(project_id)

        def prepare() -> None:
            metadata.status = "uploaded"
            metadata.error = None
            save_metadata(metadata)

        if not start_processing_task(project_id, analyze=True, reuse_processed=True, prepare=prepare):
            raise HTTPException(status_code=409, detail="该项目正在处理中，请勿重复启动。")
        return metadata
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        metadata = load_metadata(project_id)
        metadata.status = "failed"
        metadata.error = str(exc)
        save_metadata(metadata)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
