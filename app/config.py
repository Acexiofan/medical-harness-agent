import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
DEFAULT_DB_PATH = APP_DIR / "data" / "patients.db"

load_dotenv(BASE_DIR / ".env")


def get_db_path() -> Path:
    """Return the active SQLite path; tests can override it with an env var."""
    return Path(os.getenv("MEDICAL_DB_PATH", str(DEFAULT_DB_PATH))).expanduser().resolve()
