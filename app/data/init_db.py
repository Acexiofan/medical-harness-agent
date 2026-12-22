import sqlite3
import os
from contextlib import closing
from pathlib import Path

DB_PATH = os.path.join(os.path.dirname(__file__), "patients.db")


def init_patient_db(db_path=None):
    path = Path(db_path or DB_PATH).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        c = conn.cursor()

        # 患者主表（扩充科室、住院号、床号、主诉等）
        c.execute("""
    CREATE TABLE IF NOT EXISTS patients (
        patient_id TEXT PRIMARY KEY,
        inpatient_no TEXT,
        name TEXT,
        age INTEGER,
        gender TEXT,
        department TEXT,
        bed_no TEXT,
        allergy TEXT,
        diagnosis TEXT,
        medication TEXT,
        chief_complaint TEXT
    )
    """)

        # 诊断建议记录表
        c.execute("""
    CREATE TABLE IF NOT EXISTS diagnosis_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id TEXT,
        diagnosis_advice TEXT,
        confirmed_by TEXT,
        created_at TEXT
    )
    """)

        # 兼容旧表：如果已有旧 patients 表，尝试补充缺失列
        existing_cols = [row[1] for row in c.execute("PRAGMA table_info(patients)").fetchall()]
        add_cols = {
        "inpatient_no": "TEXT",
        "department": "TEXT",
        "bed_no": "TEXT",
        "chief_complaint": "TEXT",
    }
        for col, typ in add_cols.items():
            if col not in existing_cols:
                c.execute(f"ALTER TABLE patients ADD COLUMN {col} {typ}")

        # 清空并插入最新模拟数据（脱敏）
        c.execute("DELETE FROM patients")
        mock_data = [
        ("P1001", "ZY20260001", "张三", 65, "男", "内分泌科", "12床",
         "青霉素过敏", "2型糖尿病", "二甲双胍 0.5g bid", "糖尿病合并发热、感染待查"),
        ("P1002", "ZY20260002", "李四", 42, "女", "心内科", "05床",
         "无", "高血压", "氨氯地平 5mg qd", "头晕、血压控制不佳"),
        ("P1003", "ZY20260003", "王五", 78, "男", "呼吸内科", "18床",
         "磺胺类过敏", "慢阻肺合并冠心病", "噻托溴铵吸入剂", "咳嗽咳痰加重、气促")
    ]

        c.executemany("""
        INSERT INTO patients (
            patient_id, inpatient_no, name, age, gender, department,
            bed_no, allergy, diagnosis, medication, chief_complaint
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, mock_data)

        conn.commit()
    print("✅ patients.db 初始化完成（含住院号/科室/床号等字段）")


if __name__ == "__main__":
    init_patient_db()
