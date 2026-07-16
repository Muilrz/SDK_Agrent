import csv
import json
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from html import unescape
from io import StringIO
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

from app.config import settings
from app.schemas import SourceChunk, UploadedFileInfo
from app.services.chunker import build_chunks
from app.services.file_detector import detect_content_type
from app.services.storage import processed_dir


IGNORED_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    "third_party",
    "third-party",
    "vendor",
    "external",
    "externals",
    "deps",
    "dependency",
    "dependencies",
    ".idea",
    ".vscode",
}
IGNORED_SUFFIXES = {".exe", ".dll", ".so", ".dylib", ".bin", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico"}
CODE_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".swift", ".go", ".rs", ".php", ".rb", ".cs", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp"}
MARKDOWN_SUFFIXES = {".md", ".markdown", ".rst"}
TEXT_SUFFIXES = {".txt", ".json", ".yaml", ".yml", ".xml", ".csv", ".ini", ".toml", ".sh", ".bat", ".ps1"}


@dataclass
class PreprocessContext:
    project_id: str
    root: Path
    documents_dir: Path
    tables_dir: Path
    extracted_dir: Path
    doc_index: int = 0
    table_index: int = 0
    processed_file_count: int = 0
    code_file_count: int = 0
    total_code_chars: int = 0
    zip_seen_files: int = 0
    zip_extracted_files: int = 0
    zip_extracted_bytes: int = 0
    documents: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    skipped_files: list[dict[str, str]] = field(default_factory=list)

    def next_doc_id(self) -> str:
        self.doc_index += 1
        return f"doc_{self.doc_index:04d}"

    def next_table_id(self) -> str:
        self.table_index += 1
        return f"table_{self.table_index:04d}"


def preprocess_uploaded_files(project_id: str, uploaded_files: list[UploadedFileInfo]) -> tuple[dict[str, Any], list[dict[str, Any]], list[SourceChunk]]:
    context = _create_context(project_id)

    for uploaded in uploaded_files:
        path = Path(uploaded.stored_path)
        process_file(context, path, uploaded.file_name, uploaded.content_type)

    manifest = {
        "project_id": project_id,
        "documents": context.documents,
        "tables": context.tables,
        "skipped_files": context.skipped_files,
        "preprocess_stats": {
            "processed_file_count": context.processed_file_count,
            "code_file_count": context.code_file_count,
            "total_code_chars": context.total_code_chars,
            "zip_seen_files": context.zip_seen_files,
            "zip_extracted_files": context.zip_extracted_files,
            "zip_extracted_mb": round(context.zip_extracted_bytes / 1024 / 1024, 2),
            "skipped_file_count": len(context.skipped_files),
            "limits": {
                "max_zip_files": settings.max_zip_files,
                "max_zip_total_mb": settings.max_zip_total_mb,
                "max_processed_files": settings.max_processed_files,
                "max_single_file_mb": settings.max_single_file_mb,
                "max_code_files": settings.max_code_files,
                "max_total_code_chars": settings.max_total_code_chars,
            },
        },
    }
    chunk_records, chunks = build_chunks(context.root, manifest)
    manifest["chunks"] = {
        "jsonl_path": "chunks/chunks.jsonl",
        "count": len(chunk_records),
        "types": _chunk_type_counts(chunk_records),
    }
    (context.root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest, chunk_records, chunks


def _chunk_type_counts(chunk_records: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in chunk_records:
        chunk_type = record.get("chunk_type", "unknown")
        counts[chunk_type] = counts.get(chunk_type, 0) + 1
    return counts


def process_file(context: PreprocessContext, path: Path, source_file: str, content_type: str | None = None) -> None:
    if _should_ignore(path):
        _skip(context, source_file, "ignored file or directory")
        return
    if not path.exists() or not path.is_file():
        _skip(context, source_file, "not a regular file")
        return

    suffix = path.suffix.lower()
    if suffix != ".zip":
        if context.processed_file_count >= settings.max_processed_files:
            _skip(context, source_file, f"processed file budget exceeded: {settings.max_processed_files}")
            return
        if path.stat().st_size > settings.max_single_file_mb * 1024 * 1024:
            _skip(context, source_file, f"single file size exceeds {settings.max_single_file_mb} MB")
            return

    actual_type = detect_content_type(path, content_type)

    if actual_type == "application/zip" or suffix == ".zip":
        _process_zip(context, path, source_file)
    elif actual_type == "application/pdf" or suffix == ".pdf":
        _process_pdf(context, path, source_file)
    elif actual_type == "text/html" or suffix in {".html", ".htm"}:
        _process_html(context, path, source_file)
    elif suffix in MARKDOWN_SUFFIXES:
        _process_markdown(context, path, source_file, "markdown")
    elif suffix in CODE_SUFFIXES:
        _process_code(context, path, source_file)
    elif actual_type.startswith("text/") or suffix in TEXT_SUFFIXES:
        _process_text(context, path, source_file, actual_type)
    else:
        _skip(context, source_file, f"unsupported type: {actual_type}")


def chunks_from_processed_markdown(context: PreprocessContext) -> list[SourceChunk]:
    chunks: list[SourceChunk] = []
    for document in context.documents:
        markdown_path = context.root / document["markdown_path"]
        if not markdown_path.exists():
            continue
        text = markdown_path.read_text(encoding="utf-8", errors="ignore")
        for index, piece in enumerate(_split_markdown_sections(text), start=1):
            chunks.append(
                SourceChunk(
                    source_file=document["source_file"],
                    content_type="text/markdown",
                    text=piece,
                    metadata={
                        "doc_id": document["doc_id"],
                        "chunk_index": index,
                        "source_type": document["source_type"],
                        "table_refs": _table_refs(piece),
                    },
                )
            )
    return chunks


def _create_context(project_id: str) -> PreprocessContext:
    root = processed_dir(project_id)
    documents_dir = root / "documents"
    tables_dir = root / "tables"
    extracted_dir = root / "extracted"
    documents_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir.mkdir(parents=True, exist_ok=True)
    return PreprocessContext(
        project_id=project_id,
        root=root,
        documents_dir=documents_dir,
        tables_dir=tables_dir,
        extracted_dir=extracted_dir,
    )


def _process_zip(context: PreprocessContext, path: Path, source_file: str) -> None:
    extract_root = context.extracted_dir / _safe_stem(source_file)
    extract_root.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(path) as zip_file:
        members = sorted(
            [member for member in zip_file.infolist() if not member.is_dir()],
            key=lambda member: _file_priority(member.filename),
        )
        for member in members:
            context.zip_seen_files += 1
            if member.is_dir():
                continue
            member_path = Path(member.filename)
            if any(part in IGNORED_DIRS for part in member_path.parts):
                _skip(context, f"{source_file}/{member.filename}", "ignored zip member directory")
                continue
            if member.filename.startswith("/") or ".." in member_path.parts:
                _skip(context, f"{source_file}/{member.filename}", "unsafe zip member path")
                continue
            if context.zip_extracted_files >= settings.max_zip_files:
                _skip(context, f"{source_file}/{member.filename}", f"zip file budget exceeded: {settings.max_zip_files}")
                continue
            if context.zip_extracted_bytes + member.file_size > settings.max_zip_total_mb * 1024 * 1024:
                _skip(context, f"{source_file}/{member.filename}", f"zip extracted size budget exceeds {settings.max_zip_total_mb} MB")
                continue
            if Path(member.filename).suffix.lower() in IGNORED_SUFFIXES:
                _skip(context, f"{source_file}/{member.filename}", "ignored binary or image suffix")
                continue
            target = (extract_root / member.filename).resolve()
            if not str(target).startswith(str(extract_root.resolve())):
                _skip(context, f"{source_file}/{member.filename}", "zip slip path rejected")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zip_file.open(member) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            context.zip_extracted_files += 1
            context.zip_extracted_bytes += member.file_size

    for child in sorted(extract_root.rglob("*"), key=lambda item: _file_priority(item.relative_to(extract_root).as_posix())):
        if child.is_file():
            relative = child.relative_to(extract_root).as_posix()
            process_file(context, child, f"{source_file}/{relative}")


def _process_pdf(context: PreprocessContext, path: Path, source_file: str) -> None:
    _mark_processed(context)
    if settings.mineru_command:
        markdown = _run_mineru(path)
    else:
        markdown = _pdf_to_markdown_fallback(path)
    _save_markdown_document(context, source_file, "pdf", markdown)


def _process_html(context: PreprocessContext, path: Path, source_file: str) -> None:
    _mark_processed(context)
    html = path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "noscript", "nav", "footer", "aside"]):
        element.decompose()
    markdown = _html_to_markdown(soup)
    _save_markdown_document(context, source_file, "html", markdown)


def _process_markdown(context: PreprocessContext, path: Path, source_file: str, source_type: str) -> None:
    _mark_processed(context)
    markdown = path.read_text(encoding="utf-8", errors="ignore")
    _save_markdown_document(context, source_file, source_type, _normalize_markdown(markdown))


def _process_text(context: PreprocessContext, path: Path, source_file: str, source_type: str) -> None:
    _mark_processed(context)
    text = path.read_text(encoding="utf-8", errors="ignore")
    title = Path(source_file).name
    markdown = f"# {title}\n\n```text\n{text.strip()}\n```\n"
    _save_markdown_document(context, source_file, source_type, markdown)


def _process_code(context: PreprocessContext, path: Path, source_file: str) -> None:
    if context.code_file_count >= settings.max_code_files:
        _skip(context, source_file, f"code file budget exceeded: {settings.max_code_files}")
        return
    code = path.read_text(encoding="utf-8", errors="ignore")
    if context.total_code_chars + len(code) > settings.max_total_code_chars:
        _skip(context, source_file, f"total code character budget exceeds {settings.max_total_code_chars}")
        return
    context.code_file_count += 1
    context.total_code_chars += len(code)
    _mark_processed(context)
    language = _language_for_suffix(path.suffix.lower())
    symbols = _extract_code_symbols(code, path.suffix.lower())

    lines = [f"# {Path(source_file).name}", "", f"- Source: `{source_file}`", f"- Language: {language}", ""]
    includes = _extract_imports(code)
    if includes:
        lines.extend(["## Imports / Includes", ""])
        lines.extend(f"- `{item}`" for item in includes[:40])
        lines.append("")

    if symbols:
        lines.extend(["## Public Symbols", ""])
        for symbol in symbols[:80]:
            lines.append(f"### {symbol['kind']} {symbol['name']}")
            lines.append("")
            lines.append(f"- Signature: `{symbol['signature']}`")
            lines.append(f"- Line: {symbol['line']}")
            if symbol.get("comment"):
                lines.append(f"- Comment: {symbol['comment']}")
            lines.append("")
    else:
        lines.extend(["## Source Snippet", "", f"```{language}", code[:4000], "```", ""])

    _save_markdown_document(context, source_file, "code", "\n".join(lines))


def _save_markdown_document(context: PreprocessContext, source_file: str, source_type: str, markdown: str) -> None:
    doc_id = context.next_doc_id()
    clean_markdown, table_ids = _extract_markdown_tables(context, doc_id, source_file, source_type, markdown)
    relative_path = Path("documents") / f"{doc_id}.md"
    (context.root / relative_path).write_text(clean_markdown.strip() + "\n", encoding="utf-8")
    context.documents.append(
        {
            "doc_id": doc_id,
            "source_file": source_file,
            "source_type": source_type,
            "markdown_path": relative_path.as_posix(),
            "tables": table_ids,
            "status": "processed",
        }
    )


def _extract_markdown_tables(
    context: PreprocessContext,
    doc_id: str,
    source_file: str,
    source_type: str,
    markdown: str,
) -> tuple[str, list[str]]:
    lines = markdown.splitlines()
    output: list[str] = []
    table_ids: list[str] = []
    index = 0

    while index < len(lines):
        if _looks_like_markdown_table(lines, index):
            table_lines: list[str] = []
            start = index
            while index < len(lines) and "|" in lines[index].strip():
                table_lines.append(lines[index])
                index += 1

            table_id = context.next_table_id()
            anchor = f"TABLE_REF:{table_id}"
            table = _parse_markdown_table(table_lines)
            table.update(
                {
                    "table_id": table_id,
                    "doc_id": doc_id,
                    "source_file": source_file,
                    "source_type": source_type,
                    "anchor": anchor,
                    "heading_path": _heading_path(output),
                    "context_before": _context_before(output),
                    "context_after": _context_after(lines, index),
                    "line_start": start + 1,
                }
            )
            _save_table(context, table)
            table_ids.append(table_id)
            output.append(f"[{anchor}]")
            continue

        output.append(lines[index])
        index += 1

    return "\n".join(output), table_ids


def _parse_markdown_table(table_lines: list[str]) -> dict[str, Any]:
    rows = [_split_table_line(line) for line in table_lines if "|" in line]
    if len(rows) >= 2 and all(set(cell.strip()) <= {"-", ":"} for cell in rows[1]):
        headers = rows[0]
        body = rows[2:]
    else:
        headers = rows[0] if rows else []
        body = rows[1:]
    return {"caption": "", "headers": headers, "rows": body, "normalized_rows": _normalize_table_rows(headers, body)}


def _save_table(context: PreprocessContext, table: dict[str, Any]) -> None:
    table_path = Path("tables") / f"{table['table_id']}.json"
    (context.root / table_path).write_text(json.dumps(table, ensure_ascii=False, indent=2), encoding="utf-8")
    context.tables.append({"table_id": table["table_id"], "json_path": table_path.as_posix(), "source_file": table["source_file"]})


def _html_to_markdown(soup: BeautifulSoup) -> str:
    body = soup.body or soup
    parts: list[str] = []
    for child in body.children:
        parts.append(_node_to_markdown(child).strip())
    return _normalize_markdown("\n\n".join(part for part in parts if part))


def _node_to_markdown(node: Tag | NavigableString) -> str:
    if isinstance(node, NavigableString):
        return unescape(str(node)).strip()
    if not isinstance(node, Tag):
        return ""

    name = node.name.lower()
    text = " ".join(node.get_text(" ", strip=True).split())
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(name[1])
        return f"{'#' * level} {text}"
    if name == "p":
        return text
    if name in {"pre", "code"}:
        return f"```\n{node.get_text('', strip=False).strip()}\n```"
    if name == "li":
        return f"- {text}"
    if name in {"ul", "ol"}:
        return "\n".join(_node_to_markdown(child) for child in node.children).strip()
    if name == "table":
        return _html_table_to_markdown(node)
    if name == "br":
        return "\n"
    return "\n\n".join(_node_to_markdown(child) for child in node.children if _node_to_markdown(child)).strip()


def _html_table_to_markdown(table: Tag) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
        if cells:
            rows.append(cells)
    if not rows:
        return ""

    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    headers = rows[0]
    body = rows[1:]
    output = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * width) + " |"]
    output.extend("| " + " | ".join(row) + " |" for row in body)
    return "\n".join(output)


def _run_mineru(path: Path) -> str:
    command = settings.mineru_command
    if not command:
        raise RuntimeError("MINERU_COMMAND is not configured.")
    completed = subprocess.run(
        [command, str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=True,
    )
    return completed.stdout


def _pdf_to_markdown_fallback(path: Path) -> str:
    import fitz

    parts: list[str] = [f"# {path.name}"]
    with fitz.open(path) as document:
        for page_index, page in enumerate(document, start=1):
            text = page.get_text("text").strip()
            if text:
                parts.append(f"\n\n## Page {page_index}\n\n{text}")
    return "\n".join(parts)


def _extract_code_symbols(code: str, suffix: str) -> list[dict[str, Any]]:
    patterns = [
        ("class", re.compile(r"^\s*(class|struct)\s+([A-Za-z_][\w:]*)", re.MULTILINE)),
        ("function", re.compile(r"^\s*(?:def|function)\s+([A-Za-z_][\w]*)\s*\(([^)]*)\)", re.MULTILINE)),
        ("method", re.compile(r"^\s*(?:[A-Za-z_][\w:<>,~*&\s]+)\s+([A-Za-z_][\w:~]*)\s*\(([^;{}]*)\)\s*(?:const)?\s*[;{]", re.MULTILINE)),
    ]
    symbols: list[dict[str, Any]] = []
    for kind, pattern in patterns:
        for match in pattern.finditer(code):
            name = match.group(2) if kind == "class" else match.group(1)
            signature = match.group(0).strip().rstrip("{").strip()
            line = code[: match.start()].count("\n") + 1
            symbols.append({"kind": kind, "name": name, "signature": signature, "line": line, "comment": _nearest_comment(code, match.start())})
    return sorted(symbols, key=lambda item: item["line"])[:100]


def _extract_imports(code: str) -> list[str]:
    imports: list[str] = []
    for line in code.splitlines():
        stripped = line.strip()
        if stripped.startswith(("#include", "import ", "from ", "using ")):
            imports.append(stripped)
    return imports


def _nearest_comment(code: str, position: int) -> str:
    before = code[:position].splitlines()[-4:]
    comments = [line.strip().lstrip("#/ ").strip() for line in before if line.strip().startswith(("#", "//", "/*", "*"))]
    return " ".join(comments[-2:])


def _split_markdown_sections(text: str, max_chars: int = 12_000) -> list[str]:
    sections = re.split(r"(?=\n#{1,4}\s+)", "\n" + text)
    pieces: list[str] = []
    for section in sections:
        cleaned = section.strip()
        if not cleaned:
            continue
        if len(cleaned) <= max_chars:
            pieces.append(cleaned)
        else:
            pieces.extend(cleaned[start : start + max_chars] for start in range(0, len(cleaned), max_chars))
    return pieces


def _normalize_markdown(markdown: str) -> str:
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    return markdown.strip()


def _looks_like_markdown_table(lines: list[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    current = lines[index].strip()
    separator = lines[index + 1].strip()
    return "|" in current and "|" in separator and bool(re.match(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", separator))


def _split_table_line(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    reader = csv.reader(StringIO(stripped), delimiter="|")
    return [cell.strip() for cell in next(reader)]


def _normalize_table_rows(headers: list[str], rows: list[list[str]]) -> list[dict[str, str]]:
    if not headers:
        return []
    normalized = []
    for row in rows:
        normalized.append({headers[index]: row[index] if index < len(row) else "" for index in range(len(headers))})
    return normalized


def _heading_path(lines: list[str]) -> list[str]:
    headings: list[tuple[int, str]] = []
    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if not match:
            continue
        level = len(match.group(1))
        title = match.group(2).strip()
        headings = [item for item in headings if item[0] < level]
        headings.append((level, title))
    return [title for _, title in headings]


def _context_before(lines: list[str], limit: int = 500) -> str:
    return "\n".join(lines[-12:])[-limit:]


def _context_after(lines: list[str], index: int, limit: int = 500) -> str:
    return "\n".join(lines[index : index + 12])[:limit]


def _table_refs(text: str) -> list[str]:
    return re.findall(r"\[TABLE_REF:(table_\d+)\]", text)


def _skip(context: PreprocessContext, source_file: str, reason: str) -> None:
    context.skipped_files.append({"source_file": source_file, "reason": reason})


def _mark_processed(context: PreprocessContext) -> None:
    context.processed_file_count += 1


def _should_ignore(path: Path) -> bool:
    parts = {part.lower() for part in path.parts}
    return path.suffix.lower() in IGNORED_SUFFIXES or bool(parts & IGNORED_DIRS)


def _safe_stem(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(value).stem)[:80] or "archive"


def _file_priority(relative_path: str) -> tuple[int, str]:
    lower = relative_path.lower()
    parts = set(Path(lower).parts)
    if parts & IGNORED_DIRS:
        return (99, lower)
    if "readme" in lower:
        return (0, lower)
    if lower.startswith("docs/") or "/docs/" in lower:
        return (1, lower)
    if lower.startswith("examples/") or lower.startswith("samples/") or "/examples/" in lower or "/samples/" in lower:
        return (2, lower)
    if lower.startswith("include/") or "/include/" in lower or lower.startswith("inc/") or "/inc/" in lower:
        return (3, lower)
    if lower.startswith("src/") or "/src/" in lower:
        return (4, lower)
    if lower.startswith("test/") or "/test/" in lower or lower.startswith("tests/") or "/tests/" in lower:
        return (8, lower)
    return (6, lower)


def _language_for_suffix(suffix: str) -> str:
    return {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".tsx": "tsx",
        ".jsx": "jsx",
        ".java": "java",
        ".kt": "kotlin",
        ".swift": "swift",
        ".go": "go",
        ".rs": "rust",
        ".php": "php",
        ".rb": "ruby",
        ".cs": "csharp",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".c": "c",
        ".h": "cpp",
        ".hpp": "cpp",
    }.get(suffix, "")
