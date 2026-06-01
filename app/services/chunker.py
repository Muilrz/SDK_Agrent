import json
import re
from pathlib import Path
from typing import Any

from app.schemas import SourceChunk


MARKDOWN_CHUNK_CHARS = 6_000
MARKDOWN_OVERLAP_CHARS = 700
CODE_CHUNK_CHARS = 4_500
CODE_OVERLAP_CHARS = 500


def build_chunks(root: Path, manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], list[SourceChunk]]:
    chunks_dir = root / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    chunk_records: list[dict[str, Any]] = []
    source_chunks: list[SourceChunk] = []

    for document in manifest.get("documents", []):
        markdown_path = root / document["markdown_path"]
        if not markdown_path.exists():
            continue

        markdown = markdown_path.read_text(encoding="utf-8", errors="ignore")
        sections = split_markdown_sections(markdown)
        chunk_size = CODE_CHUNK_CHARS if document["source_type"] == "code" else MARKDOWN_CHUNK_CHARS
        overlap = CODE_OVERLAP_CHARS if document["source_type"] == "code" else MARKDOWN_OVERLAP_CHARS

        part_index = 1
        for section in sections:
            for piece in recursive_split(section["text"], max_chars=chunk_size, overlap=overlap):
                if not piece.strip():
                    continue
                chunk_id = f"chunk_{len(chunk_records) + 1:06d}"
                table_refs = table_refs_in_text(piece)
                record = {
                    "chunk_id": chunk_id,
                    "chunk_type": "code_symbol" if document["source_type"] == "code" else "markdown_section",
                    "doc_id": document["doc_id"],
                    "source_file": document["source_file"],
                    "source_type": document["source_type"],
                    "heading_path": section["heading_path"],
                    "text": piece.strip(),
                    "table_refs": table_refs,
                    "char_count": len(piece),
                    "chunk_index": part_index,
                    "priority": priority_for_document(document),
                }
                chunk_records.append(record)
                source_chunks.append(source_chunk_from_record(record))
                part_index += 1

    for table in manifest.get("tables", []):
        table_path = root / table["json_path"]
        if not table_path.exists():
            continue
        payload = json.loads(table_path.read_text(encoding="utf-8"))
        chunk_id = f"chunk_{len(chunk_records) + 1:06d}"
        text = table_to_embedding_text(payload)
        record = {
            "chunk_id": chunk_id,
            "chunk_type": "table",
            "doc_id": payload.get("doc_id"),
            "source_file": payload.get("source_file"),
            "source_type": payload.get("source_type"),
            "heading_path": payload.get("heading_path", []),
            "text": text,
            "table_refs": [payload.get("table_id")],
            "table_id": payload.get("table_id"),
            "json_path": table["json_path"],
            "char_count": len(text),
            "chunk_index": 1,
            "priority": 0.92,
        }
        chunk_records.append(record)
        source_chunks.append(source_chunk_from_record(record))

    chunks_path = chunks_dir / "chunks.jsonl"
    chunks_path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in chunk_records) + ("\n" if chunk_records else ""),
        encoding="utf-8",
    )
    return chunk_records, source_chunks


def split_markdown_sections(markdown: str) -> list[dict[str, Any]]:
    lines = markdown.splitlines()
    sections: list[dict[str, Any]] = []
    current: list[str] = []
    heading_stack: list[tuple[int, str]] = []
    current_heading_path: list[str] = []

    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if match:
            if current:
                sections.append({"heading_path": current_heading_path, "text": "\n".join(current).strip()})
                current = []
            level = len(match.group(1))
            title = match.group(2).strip()
            heading_stack = [item for item in heading_stack if item[0] < level]
            heading_stack.append((level, title))
            current_heading_path = [item[1] for item in heading_stack]
        current.append(line)

    if current:
        sections.append({"heading_path": current_heading_path, "text": "\n".join(current).strip()})
    return [section for section in sections if section["text"]]


def recursive_split(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    separators = ["\n### ", "\n#### ", "\n\n", "\n", "。", ". ", " ", ""]
    pieces = _recursive_split(text, max_chars, separators)
    return add_overlap(pieces, overlap, max_chars)


def _recursive_split(text: str, max_chars: int, separators: list[str]) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    if not separators:
        return [text[index : index + max_chars] for index in range(0, len(text), max_chars)]

    separator = separators[0]
    if separator and separator in text:
        raw_parts = text.split(separator)
        parts: list[str] = []
        for index, part in enumerate(raw_parts):
            if not part:
                continue
            prefix = separator if index > 0 and separator.strip() else ""
            parts.append(prefix + part)
    elif separator == "":
        return [text[index : index + max_chars] for index in range(0, len(text), max_chars)]
    else:
        return _recursive_split(text, max_chars, separators[1:])

    merged: list[str] = []
    buffer = ""
    for part in parts:
        candidate = f"{buffer}{part}" if not buffer else f"{buffer}{part}"
        if len(candidate) <= max_chars:
            buffer = candidate
            continue
        if buffer:
            merged.append(buffer)
        if len(part) > max_chars:
            merged.extend(_recursive_split(part, max_chars, separators[1:]))
            buffer = ""
        else:
            buffer = part
    if buffer:
        merged.append(buffer)
    return merged


def add_overlap(pieces: list[str], overlap: int, max_chars: int) -> list[str]:
    if not pieces or overlap <= 0:
        return pieces
    output = [pieces[0].strip()]
    for previous, current in zip(pieces, pieces[1:]):
        prefix = previous[-overlap:]
        combined = f"{prefix}\n{current}".strip()
        output.append(combined[-max_chars:] if len(combined) > max_chars else combined)
    return output


def table_to_embedding_text(table: dict[str, Any]) -> str:
    headers = table.get("headers", [])
    rows = table.get("rows", [])
    lines = [
        f"Table {table.get('table_id', '')}",
        f"Source: {table.get('source_file', '')}",
        f"Heading: {' > '.join(table.get('heading_path', []))}",
        f"Headers: {', '.join(headers)}",
    ]
    for row in rows[:80]:
        pairs = [f"{headers[index]}={value}" for index, value in enumerate(row) if index < len(headers)]
        lines.append("; ".join(pairs))
    return "\n".join(lines)


def source_chunk_from_record(record: dict[str, Any]) -> SourceChunk:
    return SourceChunk(
        source_file=record.get("source_file", ""),
        content_type="text/markdown" if record.get("chunk_type") != "table" else "application/json",
        text=record.get("text", ""),
        metadata={
            "chunk_id": record.get("chunk_id"),
            "chunk_type": record.get("chunk_type"),
            "doc_id": record.get("doc_id"),
            "source_type": record.get("source_type"),
            "heading_path": record.get("heading_path", []),
            "table_refs": record.get("table_refs", []),
            "priority": record.get("priority"),
        },
    )


def table_refs_in_text(text: str) -> list[str]:
    return re.findall(r"\[TABLE_REF:(table_\d+)\]", text)


def priority_for_document(document: dict[str, Any]) -> float:
    source_file = document.get("source_file", "").lower()
    source_type = document.get("source_type")
    if "readme" in source_file:
        return 1.0
    if "/docs/" in source_file or source_file.startswith("docs/"):
        return 0.95
    if "/examples/" in source_file or "/samples/" in source_file:
        return 0.9
    if source_type == "code":
        return 0.76
    return 0.82
