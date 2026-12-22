import re
import sqlite3
from contextlib import closing

from app.config import get_db_path
from app.plugins.base import BasePlugin


class PatientDBPlugin(BasePlugin):
    name = "verify_patient_record"
    description = (
        "核验患者档案：按患者 ID、住院号或姓名查询已登记患者的基础信息。"
        "只返回真实匹配的档案；未查到必须说明未找到，不得编造患者信息。query 只传单一检索值。"
    )

    def __init__(self):
        self.db_path = get_db_path()

    def execute(self, query: str, **kwargs):
        q = (query or "").strip()
        with closing(sqlite3.connect(get_db_path())) as conn:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()

            candidates = [q]
            # 提取 P1001 或 ZY20260001 样式
            for pattern in [r"P\d+", r"ZY\d+"]:
                m = re.search(pattern, q, re.IGNORECASE)
                if m:
                    candidates.append(m.group())
            # 提取中文姓名
            m_name = re.search(r"[\u4e00-\u9fa5]{2,4}", q)
            if m_name:
                candidates.append(m_name.group())

            rows = []
            for cand in dict.fromkeys(candidate for candidate in candidates if candidate):
                c.execute(
                    """
                    SELECT * FROM patients
                    WHERE UPPER(patient_id)=UPPER(?)
                       OR UPPER(inpatient_no)=UPPER(?)
                       OR name LIKE ?
                       OR patient_id LIKE ?
                       OR inpatient_no LIKE ?
                    """,
                    (cand, cand, f"%{cand}%", f"%{cand}%", f"%{cand}%"),
                )
                found = c.fetchall()
                if found:
                    rows = [dict(r) for r in found]
                    break

        if not rows:
            return {"status": "not_found", "data": []}
        return {"status": "success", "data": rows}
