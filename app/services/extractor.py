import zipfile
from pathlib import Path

from bs4 import BeautifulSoup

from app.schemas import SourceChunk
from app.services.file_detector import detect_content_type, is_supported


MAX_TEXT_CHARS_PER_FILE = 160_000
CHUNK_SIZE = 12_000
CHUNK_OVERLAP = 600


def extract_from_file(path: Path, content_type: str | None = None) -> list[SourceChunk]:
    actual_type = detect_content_type(path, content_type)
    if not is_supported(path, actual_type):
        return []

    if actual_type == "application/zip":
        return _extract_zip(path)
    if actual_type == "application/pdf":
        text = _extract_pdf(path)
    elif actual_type.startswith("image/"):
        return [
            SourceChunk(
                source_file=path.name,
                content_type=actual_type,
                text="",
                metadata={"image_path": str(path)},
            )
        ]
    elif actual_type == "text/html" or path.suffix.lower() in {".html", ".htm"}:
        text = _extract_html(path)
    else:
        text = _extract_text(path)

    return _split_text(path.name, actual_type, text)


def _extract_zip(path: Path) -> list[SourceChunk]:
    chunks: list[SourceChunk] = []
    extract_root = path.parent / f"{path.stem}_extracted"
    extract_root.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(path) as zip_file:
        for member in zip_file.infolist():
            if member.is_dir():
                continue
            target = (extract_root / member.filename).resolve()
            if not str(target).startswith(str(extract_root.resolve())):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zip_file.open(member) as src, target.open("wb") as dst:
                dst.write(src.read())

    for child in extract_root.rglob("*"):
        if child.is_file():
            child_type = detect_content_type(child)
            for chunk in extract_from_file(child, child_type):
                chunk.source_file = f"{path.name}/{child.relative_to(extract_root).as_posix()}"
                chunks.append(chunk)
    return chunks


def _extract_pdf(path: Path) -> str:
    import fitz

    parts: list[str] = []
    with fitz.open(path) as document:
        for page_index, page in enumerate(document, start=1):
            text = page.get_text("text").strip()
            if text:
                parts.append(f"\n\n[Page {page_index}]\n{text}")
    return "\n".join(parts)


def _extract_html(path: Path) -> str:
    html = path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()
    return soup.get_text("\n", strip=True)


def _extract_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _split_text(source_file: str, content_type: str, text: str) -> list[SourceChunk]:
    cleaned = text.strip()[:MAX_TEXT_CHARS_PER_FILE]
    if not cleaned:
        return []

    chunks: list[SourceChunk] = []
    start = 0
    index = 1
    while start < len(cleaned):
        end = min(start + CHUNK_SIZE, len(cleaned))
        chunks.append(
            SourceChunk(
                source_file=source_file,
                content_type=content_type,
                text=cleaned[start:end],
                metadata={"chunk_index": index},
            )
        )
        if end >= len(cleaned):
            break
        start = max(end - CHUNK_OVERLAP, 0)
        index += 1
    return chunks

