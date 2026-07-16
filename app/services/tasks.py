import json
from threading import Lock, Thread
from typing import Callable

from app.services.ai_analyzer import analyze_sdk_material
from app.services.chunker import source_chunk_from_record
from app.services.preprocessor import preprocess_uploaded_files
from app.services.progress import update_progress
from app.services.rag_index import build_embedding_index, reusable_embedding_index
from app.services.storage import load_metadata, processed_dir

_active_projects: set[str] = set()
_active_projects_lock = Lock()


def start_processing_task(
    project_id: str,
    analyze: bool = True,
    reuse_processed: bool = False,
    prepare: Callable[[], None] | None = None,
) -> bool:
    with _active_projects_lock:
        if project_id in _active_projects:
            return False
        _active_projects.add(project_id)

    try:
        if prepare:
            prepare()
    except Exception:
        with _active_projects_lock:
            _active_projects.discard(project_id)
        raise

    thread = Thread(target=_run_processing_task, args=(project_id, analyze, reuse_processed), daemon=True)
    thread.start()
    return True


def _run_processing_task(project_id: str, analyze: bool, reuse_processed: bool) -> None:
    try:
        process_project(project_id, analyze, reuse_processed=reuse_processed)
    finally:
        with _active_projects_lock:
            _active_projects.discard(project_id)


def process_project(project_id: str, analyze: bool = True, reuse_processed: bool = False) -> None:
    try:
        metadata = load_metadata(project_id)
        metadata.error = None

        if reuse_processed:
            manifest, chunk_records, chunks = load_preprocessed_artifacts(project_id)
            metadata.extracted_chunks = chunks
            metadata.processed_manifest_path = str(processed_dir(project_id) / "manifest.json")
            update_progress(
                metadata,
                "chunking",
                f"已复用现有预处理结果，共 {len(chunk_records)} 个 chunk。",
                current=len(chunk_records),
                total=len(chunk_records),
                status="analyzing" if analyze else "extracting",
            )
        else:
            update_progress(metadata, "preprocessing", "正在解压、过滤并预处理文件。", status="extracting")
            manifest, chunk_records, chunks = preprocess_uploaded_files(project_id, metadata.uploaded_files)
            metadata.extracted_chunks = chunks
            metadata.processed_manifest_path = str(processed_dir(project_id) / "manifest.json")
            update_progress(
                metadata,
                "chunking",
                f"预处理完成，已生成 {len(chunk_records)} 个 chunk。",
                current=len(chunk_records),
                total=len(chunk_records),
                status="extracting",
            )

        if not analyze:
            update_progress(
                metadata,
                "completed",
                "预处理和切块完成，未调用 AI 分析。",
                current=len(chunk_records),
                total=len(chunk_records),
                status="completed",
            )
            return

        root = processed_dir(project_id)
        update_progress(
            metadata,
            "embedding",
            f"正在为 {len(chunk_records)} 个 chunk 创建向量索引。",
            current=0,
            total=len(chunk_records),
            status="analyzing",
        )

        def on_embedding_progress(current: int, total: int, message: str) -> None:
            update_progress(metadata, "embedding", message, current=current, total=total, status="analyzing")

        rag_index = reusable_embedding_index(root, chunk_records)
        if rag_index:
            update_progress(
                metadata,
                "embedding",
                f"已复用现有向量索引，共 {len(chunk_records)} 个 chunk。",
                current=len(chunk_records),
                total=len(chunk_records),
                status="analyzing",
            )
        else:
            rag_index = build_embedding_index(root, chunk_records, progress_callback=on_embedding_progress)

        manifest["rag"] = rag_index
        (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        update_progress(metadata, "retrieving", "正在检索安装、API、技术路线等相关上下文。", status="analyzing")
        update_progress(metadata, "generating_report", "正在调用模型生成结构化 SDK 分析报告。", status="analyzing")
        metadata.analysis = analyze_sdk_material(chunks, processed_root=root)
        metadata.error = None
        update_progress(metadata, "completed", "分析完成。", current=1, total=1, status="completed")
    except Exception as exc:
        metadata = load_metadata(project_id)
        metadata.error = str(exc)
        update_progress(metadata, "failed", f"处理失败：{exc}", status="failed")


def load_preprocessed_artifacts(project_id: str) -> tuple[dict, list[dict], list]:
    root = processed_dir(project_id)
    manifest_path = root / "manifest.json"
    chunks_path = root / "chunks" / "chunks.jsonl"
    if not manifest_path.exists() or not chunks_path.exists():
        raise FileNotFoundError("当前项目还没有可复用的预处理结果，请先上传并完成预处理。")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    chunk_records = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    chunks = [source_chunk_from_record(record) for record in chunk_records]
    return manifest, chunk_records, chunks
