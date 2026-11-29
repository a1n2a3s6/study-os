"""STUDY OS — Central Configuration & Environment Loader."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
DATA_DIR = Path("/tmp/study_os_data") if IS_VERCEL else (BASE_DIR / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_dotenv() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


class Settings:
    APP_NAME: str = "STUDY OS"
    TAGLINE: str = "كل يوم محسوب. كل خطوة بتقربك."
    SECRET_KEY: str = os.environ.get(
        "STUDY_OS_SECRET_KEY", "study-os-local-dev-secret-change-in-production"
    )
    DB_PATH: Path = Path(
        os.environ.get("STUDY_OS_DB_PATH", str(DATA_DIR / "study_os.db"))
    )
    HOST: str = os.environ.get("STUDY_OS_HOST", "127.0.0.1")
    PORT: int = int(os.environ.get("STUDY_OS_PORT", "8000"))
    DEFAULT_TIMEZONE: str = os.environ.get("STUDY_OS_TIMEZONE", "Asia/Kuwait")
    AI_PROVIDER: str = os.environ.get("AI_PROVIDER", "local").lower()
    AI_API_KEY: str = os.environ.get("AI_API_KEY", "")
    AI_MODEL: str = os.environ.get("AI_MODEL", "gpt-4o-mini")
    AI_BASE_URL: str = os.environ.get("AI_BASE_URL", "")
    PRAYER_ONLINE_SYNC: bool = (
        os.environ.get("PRAYER_ONLINE_SYNC", "false").lower() == "true"
    )


settings = Settings()
