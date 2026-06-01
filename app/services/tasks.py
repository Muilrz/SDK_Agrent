import json
from threading import Thread

from app.services.ai_analyzer import analyze_sdk_material
from app.services.preprocessor import preprocess_uploaded_files
from app.services.rag_index import build_embedding_index
from app.services.storage import load_metadata, processed_dir, save_metadata


def start_processing_task(project_id: str, analyze: bool = True) -> None:
    thread = Thread(target=process_project, args=(project_id, analyze), daemon=True)
    thread.start()


def process_project(project_id: str, analyze: bool = True) -> None:
    try:
        metadata = load_metadata(project_id)
        metadata.status = "extracting"
        metadata.error = None
        save_metadata(metadata)

        manifest, chunk_records, chunks = preprocess_uploaded_files(project_id, metadata.uploaded_files)
        metadata.extracted_chunks = chunks
        metadata.processed_manifest_path = str(processed_dir(project_id) / "manifest.json")

        if not analyze:
            metadata.status = "completed"
            save_metadata(metadata)
            return

        metadata.status = "analyzing"
        save_metadata(metadata)

        root = processed_dir(project_id)
        rag_index = build_embedding_index(root, chunk_records)
        manifest["rag"] = rag_index
        (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        metadata.analysis = analyze_sdk_material(chunks, processed_root=root)
        metadata.status = "completed"
        metadata.error = None
        save_metadata(metadata)
    except Exception as exc:
        metadata = load_metadata(project_id)
        metadata.status = "failed"
        metadata.error = str(exc)
        save_metadata(metadata)
