import json
import math
import shutil
from pathlib import Path
from typing import Any, Callable

from openai import OpenAI

from app.config import settings


ProgressCallback = Callable[[int, int, str], None]


TASK_QUERIES = {
    "installation": "SDK installation quickstart setup dependency package manager import initialize 安装 快速开始 依赖 初始化",
    "authentication": "SDK authentication authorization token api key secret credential signature oauth 认证 鉴权 密钥 令牌 签名",
    "core_apis": "SDK core API methods classes functions parameters return values examples table 接口 方法 类 函数 参数 返回 示例",
    "technical_route": "SDK architecture integration layers runtime dependencies data flow deployment security 技术路线 架构 接入层 数据流 部署 安全",
    "development_roadmap": "SDK development roadmap integration workflow milestones testing release 开发路线 接入流程 测试 发布",
}


def build_embedding_index(root: Path, chunks: list[dict[str, Any]], progress_callback: ProgressCallback | None = None) -> dict[str, Any]:
    rag_dir = root / "rag"
    rag_dir.mkdir(parents=True, exist_ok=True)
    index_path = rag_dir / "index.jsonl"

    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = OpenAI(api_key=settings.openai_api_key)
    records: list[dict[str, Any]] = []
    total = len(chunks)
    batches = _batches(chunks, size=64)
    batch_count = len(batches)

    for batch_index, batch in enumerate(batches, start=1):
        if progress_callback:
            progress_callback(
                len(records),
                total,
                f"正在为 {total} 个 chunk 创建向量索引：请求第 {batch_index}/{batch_count} 批。",
            )
        inputs = [_embedding_input(record) for record in batch]
        response = client.embeddings.create(model=settings.embedding_model, input=inputs)
        for record, item in zip(batch, response.data):
            indexed = {
                "chunk_id": record["chunk_id"],
                "chunk_type": record["chunk_type"],
                "doc_id": record.get("doc_id"),
                "source_file": record.get("source_file"),
                "source_type": record.get("source_type"),
                "heading_path": record.get("heading_path", []),
                "table_refs": record.get("table_refs", []),
                "table_id": record.get("table_id"),
                "json_path": record.get("json_path"),
                "priority": record.get("priority", 0.8),
                "text": record.get("text", ""),
                "embedding": item.embedding,
            }
            records.append(indexed)
        if progress_callback:
            progress_callback(
                len(records),
                total,
                f"正在为 {total} 个 chunk 创建向量索引：已完成第 {batch_index}/{batch_count} 批。",
            )

    index_path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + ("\n" if records else ""),
        encoding="utf-8",
    )
    return {
        "jsonl_path": "rag/index.jsonl",
        "count": len(records),
        "embedding_model": settings.embedding_model,
    }


def reusable_embedding_index(root: Path, chunks: list[dict[str, Any]]) -> dict[str, Any] | None:
    index_path = root / "rag" / "index.jsonl"
    if not index_path.exists():
        source_path = _find_matching_project_index(root, chunks)
        if not source_path:
            return None
        index_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, index_path)

    index_records = load_index(root)
    if len(index_records) != len(chunks):
        return None

    chunk_ids = [record.get("chunk_id") for record in chunks]
    index_chunk_ids = [record.get("chunk_id") for record in index_records]
    if chunk_ids != index_chunk_ids:
        return None

    chunk_texts = [record.get("text", "") for record in chunks]
    index_texts = [record.get("text", "") for record in index_records]
    if chunk_texts != index_texts:
        return None

    return {
        "jsonl_path": "rag/index.jsonl",
        "count": len(index_records),
        "embedding_model": settings.embedding_model,
        "reused": True,
    }


def _find_matching_project_index(root: Path, chunks: list[dict[str, Any]]) -> Path | None:
    projects_root = root.parent.parent
    if not projects_root.exists():
        return None

    chunk_texts = [record.get("text", "") for record in chunks]
    for candidate in projects_root.glob("*/processed/rag/index.jsonl"):
        if candidate == root / "rag" / "index.jsonl":
            continue
        try:
            records = [json.loads(line) for line in candidate.read_text(encoding="utf-8").splitlines() if line.strip()]
        except Exception:
            continue
        if len(records) != len(chunks):
            continue
        if [record.get("text", "") for record in records] == chunk_texts:
            return candidate
    return None


def ensure_embedding_index(root: Path) -> dict[str, Any]:
    index_path = root / "rag" / "index.jsonl"
    if index_path.exists():
        return {
            "jsonl_path": "rag/index.jsonl",
            "count": len(load_index(root)),
            "embedding_model": settings.embedding_model,
        }

    chunks_path = root / "chunks" / "chunks.jsonl"
    if not chunks_path.exists():
        raise FileNotFoundError("chunks.jsonl not found. Upload and preprocess materials first.")
    chunks = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return build_embedding_index(root, chunks)


def build_rag_context(root: Path, max_chars: int = 90_000) -> str:
    index_records = load_index(root)
    if not index_records:
        return ""

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()

    for task, query in TASK_QUERIES.items():
        for record in retrieve_by_query(root, query, task=task, limit=6):
            if record["chunk_id"] in seen:
                continue
            seen.add(record["chunk_id"])
            selected.append(record)

    return format_records_context(root, selected, max_chars=max_chars)


def retrieve_by_query(root: Path, query: str, task: str = "qa", limit: int = 8) -> list[dict[str, Any]]:
    index_records = load_index(root)
    if not index_records:
        return []
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")

    client = OpenAI(api_key=settings.openai_api_key)
    query_embedding = client.embeddings.create(model=settings.embedding_model, input=query).data[0].embedding
    records = retrieve(index_records, query_embedding, task=task, limit=limit)
    output: list[dict[str, Any]] = []
    for record in records:
        enriched = dict(record)
        enriched["retrieval_task"] = task
        output.append(enriched)
    return output


def format_records_context(root: Path, records: list[dict[str, Any]], max_chars: int = 40_000) -> str:
    parts: list[str] = []
    total = 0
    for record in records:
        block = format_context_block(root, record)
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
    return "\n".join(parts)


def load_index(root: Path) -> list[dict[str, Any]]:
    index_path = root / "rag" / "index.jsonl"
    if not index_path.exists():
        return []
    return [json.loads(line) for line in index_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def retrieve(index_records: list[dict[str, Any]], query_embedding: list[float], task: str, limit: int) -> list[dict[str, Any]]:
    scored: list[tuple[float, dict[str, Any]]] = []
    for record in index_records:
        score = cosine_similarity(query_embedding, record["embedding"]) * float(record.get("priority") or 0.8)
        score += task_type_boost(task, record.get("chunk_type", ""))
        scored.append((score, record))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [record for _, record in scored[:limit]]


def format_context_block(root: Path, record: dict[str, Any]) -> str:
    metadata = {
        "chunk_id": record.get("chunk_id"),
        "chunk_type": record.get("chunk_type"),
        "source_file": record.get("source_file"),
        "heading_path": record.get("heading_path"),
        "table_refs": record.get("table_refs"),
        "retrieval_task": record.get("retrieval_task"),
    }
    text = record.get("text", "")
    tables = load_related_tables(root, record)
    if tables:
        text = f"{text}\n\nRELATED_TABLE_JSON:\n{json.dumps(tables, ensure_ascii=False, indent=2)}"
    return f"\n\n--- RAG_CHUNK {json.dumps(metadata, ensure_ascii=False)} ---\n{text}"


def load_related_tables(root: Path, record: dict[str, Any]) -> list[dict[str, Any]]:
    table_ids = [item for item in record.get("table_refs", []) if item]
    if record.get("table_id"):
        table_ids.append(record["table_id"])
    unique_ids = []
    for table_id in table_ids:
        if table_id not in unique_ids:
            unique_ids.append(table_id)

    tables: list[dict[str, Any]] = []
    for table_id in unique_ids:
        table_path = root / "tables" / f"{table_id}.json"
        if table_path.exists():
            tables.append(json.loads(table_path.read_text(encoding="utf-8")))
    return tables


def cosine_similarity(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def task_type_boost(task: str, chunk_type: str) -> float:
    if task in {"core_apis", "qa"} and chunk_type in {"table", "code_symbol"}:
        return 0.08
    if task == "installation" and chunk_type == "markdown_section":
        return 0.04
    if task == "technical_route" and chunk_type in {"markdown_section", "code_symbol"}:
        return 0.04
    return 0.0


def _embedding_input(record: dict[str, Any]) -> str:
    heading = " > ".join(record.get("heading_path", []))
    return (
        f"Type: {record.get('chunk_type')}\n"
        f"Source: {record.get('source_file')}\n"
        f"Heading: {heading}\n"
        f"{record.get('text', '')}"
    )[:8000]


def _batches(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[index : index + size] for index in range(0, len(items), size)]
