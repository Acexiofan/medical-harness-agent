import json
import math
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from app.config import get_db_path


_schema_lock = threading.Lock()
_schema_ready_paths: set[str] = set()

SEED_DOCTORS = (
    ("D001", "李医生", "li.doctor@hospital.example", "主治医师", "内分泌科"),
    ("D002", "张主任", "zhang.director@hospital.example", "主任医师", "心内科"),
    ("D003", "王医生", None, "住院医师", "呼吸内科"),
)


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _connect() -> sqlite3.Connection:
    path = str(get_db_path())
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


def ensure_workflow_schema() -> None:
    path = str(get_db_path())
    if path in _schema_ready_paths:
        return
    with _schema_lock:
        if path in _schema_ready_paths:
            return
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS diagnosis_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id TEXT,
                    diagnosis_advice TEXT,
                    confirmed_by TEXT,
                    created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS doctors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT,
                    title TEXT,
                    department TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS review_tasks (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT,
                    doctor_id TEXT,
                    patient_id TEXT,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    status TEXT NOT NULL,
                    can_write_ehr INTEGER NOT NULL DEFAULT 0,
                    evaluation_json TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    written_record_id INTEGER
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doctor_id TEXT NOT NULL,
                    task_id TEXT,
                    patient_id TEXT,
                    channel TEXT NOT NULL,
                    recipient TEXT,
                    subject TEXT,
                    body TEXT,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    read_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_review_tasks_doctor
                    ON review_tasks(doctor_id);
                CREATE INDEX IF NOT EXISTS idx_notifications_doctor
                    ON notifications(doctor_id, created_at);
                """
            )
            review_task_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(review_tasks)").fetchall()
            }
            if "thread_id" not in review_task_columns:
                conn.execute("ALTER TABLE review_tasks ADD COLUMN thread_id TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_review_tasks_thread "
                "ON review_tasks(thread_id, created_at)"
            )
            doctor_count = conn.execute("SELECT COUNT(*) FROM doctors").fetchone()[0]
            if doctor_count == 0:
                created_at = now_text()
                conn.executemany(
                    """
                    INSERT INTO doctors (id, name, email, title, department, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [(*doctor, created_at) for doctor in SEED_DOCTORS],
                )
            conn.commit()
            _schema_ready_paths.add(path)
        finally:
            conn.close()


def list_doctors() -> list[dict[str, Any]]:
    ensure_workflow_schema()
    with _connection() as conn:
        rows = conn.execute(
            "SELECT id, name, email, title, department FROM doctors ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def get_doctor(doctor_id: str) -> dict[str, Any] | None:
    ensure_workflow_schema()
    with _connection() as conn:
        row = conn.execute(
            "SELECT id, name, email, title, department FROM doctors WHERE id = ?",
            (doctor_id,),
        ).fetchone()
    return dict(row) if row else None


def _decode_task(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    task = dict(row)
    task["can_write_ehr"] = bool(task["can_write_ehr"])
    task["evaluation"] = json.loads(task.pop("evaluation_json"))
    task["evidence"] = json.loads(task.pop("evidence_json"))
    return task


def create_review_task(task: dict[str, Any]) -> None:
    ensure_workflow_schema()
    created_at = task.get("created_at") or now_text()
    with _connection() as conn:
        conn.execute(
            """
            INSERT INTO review_tasks (
                id, thread_id, doctor_id, patient_id, question, answer, status, can_write_ehr,
                evaluation_json, evidence_json, created_at, updated_at, written_record_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task["id"],
                task.get("thread_id"),
                task.get("doctor_id"),
                task.get("patient_id"),
                task["question"],
                task["answer"],
                task["status"],
                int(bool(task["can_write_ehr"])),
                json.dumps(task["evaluation"], ensure_ascii=False),
                json.dumps(task["evidence"], ensure_ascii=False),
                created_at,
                created_at,
                None,
            ),
        )
        conn.commit()


def get_review_task(task_id: str) -> dict[str, Any] | None:
    ensure_workflow_schema()
    with _connection() as conn:
        row = conn.execute("SELECT * FROM review_tasks WHERE id = ?", (task_id,)).fetchone()
    return _decode_task(row)


def get_thread_history(thread_id: str, limit: int = 6) -> list[dict[str, Any]]:
    """Return prior turns for a conversation thread in chronological order."""
    ensure_workflow_schema()
    with _connection() as conn:
        rows = conn.execute(
            """
            SELECT id, thread_id, doctor_id, patient_id, question, answer, status, created_at
            FROM review_tasks
            WHERE thread_id = ?
              AND can_write_ehr = 1
              AND status IN ('awaiting_review', 'written')
            ORDER BY rowid DESC
            LIMIT ?
            """,
            (thread_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def claim_review_task(task_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """Atomically move a task from awaiting_review to writing.

    Returns (task, error_code); error_code is one of not_found, blocked,
    already_written, not_reviewable or in_progress.
    """
    ensure_workflow_schema()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM review_tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            conn.rollback()
            return None, "not_found"
        task = _decode_task(row)
        if not task["can_write_ehr"] or task["status"].startswith("blocked"):
            conn.rollback()
            return task, "blocked"
        if task["status"] == "written":
            conn.rollback()
            return task, "already_written"
        if task["status"] == "writing":
            conn.rollback()
            return task, "in_progress"
        if task["status"] != "awaiting_review":
            conn.rollback()
            return task, "not_reviewable"
        conn.execute(
            "UPDATE review_tasks SET status = 'writing', updated_at = ? WHERE id = ?",
            (now_text(), task_id),
        )
        conn.commit()
        task["status"] = "writing"
        return task, None
    finally:
        conn.close()


def release_review_task(task_id: str) -> None:
    ensure_workflow_schema()
    with _connection() as conn:
        conn.execute(
            """
            UPDATE review_tasks
            SET status = 'awaiting_review', updated_at = ?
            WHERE id = ? AND status = 'writing'
            """,
            (now_text(), task_id),
        )
        conn.commit()


def finish_review_task(
    task_id: str, record_id: int | None, final_answer: str | None = None
) -> None:
    ensure_workflow_schema()
    with _connection() as conn:
        conn.execute(
            """
            UPDATE review_tasks
            SET status = 'written', written_record_id = ?, updated_at = ?,
                answer = COALESCE(?, answer)
            WHERE id = ?
            """,
            (record_id, now_text(), final_answer, task_id),
        )
        conn.commit()


def create_notification(
    *,
    doctor_id: str,
    task_id: str,
    patient_id: str,
    channel: str,
    recipient: str | None,
    subject: str,
    body: str,
    status: str,
    error_message: str | None = None,
) -> dict[str, Any]:
    ensure_workflow_schema()
    created_at = now_text()
    with _connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO notifications (
                doctor_id, task_id, patient_id, channel, recipient, subject, body,
                status, error_message, created_at, read_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doctor_id,
                task_id,
                patient_id,
                channel,
                recipient,
                subject,
                body,
                status,
                error_message,
                created_at,
                None,
            ),
        )
        notification_id = cursor.lastrowid
        conn.commit()
    return {"id": notification_id, "created_at": created_at}


def list_doctor_notifications(
    doctor_id: str,
    status: str = "all",
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    ensure_workflow_schema()
    where = "doctor_id = ? AND channel = 'in_app' AND status = 'sent'"
    if status == "unread":
        where += " AND read_at IS NULL"
    elif status == "read":
        where += " AND read_at IS NOT NULL"
    with _connection() as conn:
        filtered_count = conn.execute(
            f"SELECT COUNT(*) FROM notifications WHERE {where}",  # noqa: S608
            (doctor_id,),
        ).fetchone()[0]
        total_pages = max(1, math.ceil(filtered_count / page_size))
        page = min(max(1, page), total_pages)
        offset = (page - 1) * page_size
        rows = conn.execute(
            f"""
            SELECT id, doctor_id, task_id, patient_id, channel, recipient, subject,
                   body, status, error_message, created_at, read_at
            FROM notifications
            WHERE {where}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,  # noqa: S608
            (doctor_id, page_size, offset),
        ).fetchall()
        counts = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN read_at IS NULL THEN 1 ELSE 0 END), 0) AS unread
            FROM notifications
            WHERE doctor_id = ? AND channel = 'in_app' AND status = 'sent'
            """,
            (doctor_id,),
        ).fetchone()
    total = int(counts["total"])
    unread = int(counts["unread"])
    return {
        "doctor_id": doctor_id,
        "status": status,
        "total_count": total,
        "unread_count": unread,
        "read_count": total - unread,
        "filtered_count": int(filtered_count),
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "notifications": [dict(row) for row in rows],
    }


def get_doctor_notification_counts(doctor_id: str) -> dict[str, int]:
    ensure_workflow_schema()
    with _connection() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN read_at IS NULL THEN 1 ELSE 0 END), 0) AS unread
            FROM notifications
            WHERE doctor_id = ? AND channel = 'in_app' AND status = 'sent'
            """,
            (doctor_id,),
        ).fetchone()
    total = int(row["total"])
    unread = int(row["unread"])
    return {"total_count": total, "unread_count": unread, "read_count": total - unread}


REVIEW_TASK_STATUS_META: dict[str, tuple[str, str]] = {
    "awaiting_review": ("等待医生审核", "waiting"),
    "writing": ("正在写入病历", "waiting"),
    "written": ("已写入病历", "written"),
    "blocked_by_evidence": ("证据不足 · 已阻断", "blocked"),
    "blocked_by_evaluation": ("评估未通过 · 已阻断", "blocked"),
}
REVIEW_TASK_FILTERS = ("all", "awaiting_review", "written", "blocked")


def _task_filter_bucket(status: str) -> str:
    if status == "written":
        return "written"
    if status.startswith("blocked"):
        return "blocked"
    return "awaiting_review"


def _preview(text: str, limit: int = 120) -> str:
    compact = " ".join(str(text or "").split())
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


def list_review_tasks(
    doctor_id: str | None = None,
    status: str = "all",
    page: int = 1,
    page_size: int = 5,
) -> dict[str, Any]:
    """Server-side paginated review-task ledger (including blocked attempts)."""
    ensure_workflow_schema()
    clauses: list[str] = []
    params: list[Any] = []
    if doctor_id:
        clauses.append("t.doctor_id = ?")
        params.append(doctor_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with _connection() as conn:
        rows = conn.execute(
            f"""
            SELECT t.id, t.thread_id, t.doctor_id, t.patient_id, t.question, t.status,
                   t.can_write_ehr, t.evaluation_json, t.created_at, t.updated_at,
                   t.written_record_id, p.name AS patient_name,
                   p.inpatient_no AS inpatient_no, p.department AS department
            FROM review_tasks t
            LEFT JOIN patients p ON p.patient_id = t.patient_id
            {where}
            ORDER BY t.created_at DESC, t.rowid DESC
            """,  # noqa: S608
            params,
        ).fetchall()

    counts = {"all": 0, "awaiting_review": 0, "written": 0, "blocked": 0}
    buckets: list[str] = []
    for row in rows:
        bucket = _task_filter_bucket(str(row["status"]))
        buckets.append(bucket)
        counts["all"] += 1
        counts[bucket] += 1
    selected = [
        row for row, bucket in zip(rows, buckets) if status == "all" or bucket == status
    ]
    total = len(selected)
    total_pages = max(1, math.ceil(total / page_size))
    page = min(max(1, page), total_pages)
    start = (page - 1) * page_size

    tasks: list[dict[str, Any]] = []
    for row in selected[start : start + page_size]:
        task = dict(row)
        try:
            evaluation = json.loads(task.pop("evaluation_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            evaluation = {}
        status_value = str(task["status"])
        status_label, status_tone = REVIEW_TASK_STATUS_META.get(
            status_value, (status_value, "waiting")
        )
        scoring = evaluation.get("scoring") or {}
        not_scored = scoring.get("kind") == "not_scored" or (
            evaluation.get("blocked") and not scoring
        )
        credibility = None
        if not not_scored:
            credibility = {
                "score": int(round(float(evaluation.get("score") or 0) * 100)),
                "pass": bool(evaluation.get("pass")),
                "grade": scoring.get("grade"),
                "grade_label": scoring.get("grade_label"),
            }
        question = str(task.pop("question") or "")
        tasks.append(
            {
                "id": task["id"],
                "thread_id": task["thread_id"],
                "doctor_id": task["doctor_id"],
                "patient_id": task["patient_id"],
                "patient_name": task["patient_name"],
                "inpatient_no": task["inpatient_no"],
                "department": task["department"],
                "status": status_value,
                "status_label": status_label,
                "status_tone": status_tone,
                "can_write_ehr": bool(task["can_write_ehr"]),
                "question_preview": _preview(question),
                "question_length": len(question.strip()),
                "credibility": credibility,
                "created_at": task["created_at"],
                "updated_at": task["updated_at"],
                "written_record_id": task["written_record_id"],
            }
        )
    return {
        "doctor_id": doctor_id,
        "status": status,
        "counts": counts,
        "tasks": tasks,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def mark_doctor_notification_read(doctor_id: str, notification_id: int) -> int:
    ensure_workflow_schema()
    with _connection() as conn:
        cursor = conn.execute(
            """
            UPDATE notifications
            SET read_at = ?
            WHERE id = ? AND doctor_id = ? AND channel = 'in_app'
              AND status = 'sent' AND read_at IS NULL
            """,
            (now_text(), notification_id, doctor_id),
        )
        conn.commit()
        return cursor.rowcount


def mark_doctor_notifications_read(doctor_id: str) -> int:
    ensure_workflow_schema()
    with _connection() as conn:
        cursor = conn.execute(
            """
            UPDATE notifications
            SET read_at = ?
            WHERE doctor_id = ? AND channel = 'in_app' AND status = 'sent' AND read_at IS NULL
            """,
            (now_text(), doctor_id),
        )
        conn.commit()
        return cursor.rowcount
