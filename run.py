"""STUDY OS — Single-Command Production Launcher."""
from __future__ import annotations

import uvicorn

from backend.config import settings
from backend.database import init_db
from backend.seed import ensure_default_account

if __name__ == "__main__":
    init_db()
    ensure_default_account()
    print(f"STUDY OS running at http://{settings.HOST}:{settings.PORT}")
    print("Default local student account: student@studyos.local / studyos2026")
    uvicorn.run("backend.main:app", host=settings.HOST, port=settings.PORT, reload=False)
