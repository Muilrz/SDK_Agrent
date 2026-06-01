import mimetypes
from pathlib import Path


TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".csv",
    ".ini",
    ".toml",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".kt",
    ".swift",
    ".go",
    ".rs",
    ".php",
    ".rb",
    ".cs",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".sh",
    ".bat",
    ".ps1",
}


def detect_content_type(path: Path, provided_type: str | None = None) -> str:
    suffix = path.suffix.lower()
    if provided_type and provided_type != "application/octet-stream":
        return provided_type
    if suffix == ".pdf":
        return "application/pdf"
    if suffix == ".zip":
        return "application/zip"
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
        return f"image/{suffix.lstrip('.')}".replace("jpg", "jpeg")
    if suffix in {".html", ".htm"}:
        return "text/html"
    if suffix in TEXT_EXTENSIONS:
        return "text/plain"
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def is_supported(path: Path, content_type: str) -> bool:
    if content_type.startswith("text/"):
        return True
    if content_type in {"application/pdf", "application/zip"}:
        return True
    if content_type.startswith("image/"):
        return True
    return path.suffix.lower() in TEXT_EXTENSIONS

