import sqlite3
from datetime import datetime

from app.config import get_db_path
from app.plugins.base import BasePlugin


class DiagnosisWriterPlugin(BasePlugin):
    name = "add_patient_diagnosis"
    description = (
        "将经医生人工确认后的诊断建议写入患者病历数据库。"
        "仅在人工确认后调用。参数：patient_id（如 P1001），diagnosis_advice（确认后的诊断建议文本）"
    )

    def __init__(self):
        self.db_path = get_db_path()

    def to_tool_schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_id": {"type": "string", "description": "患者ID"},
                        "diagnosis_advice": {"type": "string", "description": "人工确认后的诊断建议内容"}
                    },
                    "required": ["patient_id", "diagnosis_advice"]
                }
            }
        }

    def execute(
        self,
        query: str = "",
        patient_id: str = "",
        diagnosis_advice: str = "",
        confirmed_by: str = "人工确认医生",
        **kwargs,
    ):
        if not patient_id or not diagnosis_advice:
            return {"status": "error", "message": "patient_id 和 diagnosis_advice 不能为空"}

        conn = sqlite3.connect(get_db_path())
        c = conn.cursor()

        # 建诊断建议记录表
        c.execute("""CREATE TABLE IF NOT EXISTS diagnosis_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT,
            diagnosis_advice TEXT,
            confirmed_by TEXT,
            created_at TEXT
        )""")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c.execute(
            "INSERT INTO diagnosis_records (patient_id, diagnosis_advice, confirmed_by, created_at) VALUES (?, ?, ?, ?)",
            (patient_id, diagnosis_advice, confirmed_by or "人工确认医生", now),
        )
        record_id = c.lastrowid
        conn.commit()
        conn.close()

        return {
            "status": "success",
            "record_id": record_id,
            "message": f"已为患者 {patient_id} 添加诊断建议",
            "patient_id": patient_id,
            "confirmed_by": confirmed_by or "人工确认医生",
            "created_at": now,
        }
