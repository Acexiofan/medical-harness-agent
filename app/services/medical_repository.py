import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.config import get_db_path


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _like_pattern(keyword: str) -> str:
    escaped = keyword.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def search_patients(keyword: str) -> list[dict[str, Any]]:
    pattern = _like_pattern(keyword)
    with _connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM patients
            WHERE UPPER(patient_id) LIKE UPPER(?) ESCAPE '!'
               OR UPPER(COALESCE(inpatient_no, '')) LIKE UPPER(?) ESCAPE '!'
               OR COALESCE(name, '') LIKE ? ESCAPE '!'
               OR COALESCE(department, '') LIKE ? ESCAPE '!'
            ORDER BY patient_id
            """,
            (pattern, pattern, pattern, pattern),
        ).fetchall()
    return [dict(row) for row in rows]


def get_patient(patient_id: str) -> dict[str, Any] | None:
    with _connection() as conn:
        row = conn.execute(
            "SELECT * FROM patients WHERE UPPER(patient_id) = UPPER(?)",
            (patient_id,),
        ).fetchone()
    return dict(row) if row else None


def search_diagnosis_records(keyword: str) -> list[dict[str, Any]]:
    pattern = _like_pattern(keyword)
    with _connection() as conn:
        rows = conn.execute(
            """
            SELECT r.*, p.name AS patient_name, p.inpatient_no AS inpatient_no
            FROM diagnosis_records AS r
            LEFT JOIN patients AS p ON p.patient_id = r.patient_id
            WHERE r.patient_id IN (
                SELECT patient_id FROM patients
                WHERE UPPER(patient_id) LIKE UPPER(?) ESCAPE '!'
                   OR UPPER(COALESCE(inpatient_no, '')) LIKE UPPER(?) ESCAPE '!'
                   OR COALESCE(name, '') LIKE ? ESCAPE '!'
            )
               OR UPPER(r.patient_id) LIKE UPPER(?) ESCAPE '!'
            ORDER BY r.id DESC
            """,
            (pattern, pattern, pattern, pattern),
        ).fetchall()
    return [dict(row) for row in rows]


def list_patient_diagnoses(patient_id: str) -> list[dict[str, Any]]:
    with _connection() as conn:
        rows = conn.execute(
            "SELECT * FROM diagnosis_records WHERE patient_id = ? ORDER BY id DESC",
            (patient_id,),
        ).fetchall()
    return [dict(row) for row in rows]
