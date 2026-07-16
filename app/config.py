import os
from pathlib import Path


def _read_dotenv() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_read_dotenv()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1")
    embedding_model: str = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    storage_dir: Path = Path(os.getenv("APP_STORAGE_DIR", "storage"))
    mineru_command: str | None = os.getenv("MINERU_COMMAND") or None
    max_zip_files: int = _int_env("MAX_ZIP_FILES", 300)
    max_zip_total_mb: int = _int_env("MAX_ZIP_TOTAL_MB", 200)
    max_processed_files: int = _int_env("MAX_PROCESSED_FILES", 120)
    max_single_file_mb: int = _int_env("MAX_SINGLE_FILE_MB", 5)
    max_code_files: int = _int_env("MAX_CODE_FILES", 60)
    max_total_code_chars: int = _int_env("MAX_TOTAL_CODE_CHARS", 500_000)


settings = Settings()
