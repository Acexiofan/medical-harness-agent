import logging
import os

from app.config import get_db_path


logger = logging.getLogger(__name__)


def ensure_demo_database_if_needed() -> None:
    """Create a fresh demo DB for ephemeral cloud deployments when enabled.

    Production keeps using the existing database. Set MEDICAL_SEED_DEMO=true only
    for demo deployments (for example Leapcell, whose /tmp is ephemeral).
    """
    enabled = os.getenv("MEDICAL_SEED_DEMO", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if not enabled:
        return
    database_path = get_db_path()
    if database_path.exists():
        return
    from app.data.init_db import init_patient_db

    database_path.parent.mkdir(parents=True, exist_ok=True)
    init_patient_db(database_path)
    logger.info("Seeded demo database at %s", database_path)
