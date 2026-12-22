import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import BASE_DIR, DEFAULT_DB_PATH
from app.core.llm_adapter import LLMConfigurationError
from app.harness.evaluator import MedicalEvaluator
from app.main import app
from app.plugins.medical_rag import MedicalRAGPlugin, load_embedding_model
from app.services import notification_service
from app.services.workflow_repository import get_review_task


DRAFT = (
    "## 患者信息\n\n"
    "- 患者：张三，男，65 岁；患者 ID：P1001。\n"
    "- 过敏史：**青霉素过敏**。\n\n"
    "## 指南依据\n\n"
    "- 【2型糖尿病诊疗指南】一线用药：二甲双胍，若无禁忌症推荐作为首选。\n\n"
    "## 临床诊断建议\n\n"
    "### 1. 初步诊断 / 病情评估\n\n"
    "2 型糖尿病，当前依据仅覆盖用药原则，其他病情信息现有依据未提供。\n\n"
    "### 2. 并发症或高危风险提示\n\n"
    "现有依据未提供个体化风险结论，请结合床旁评估。\n\n"
    "### 3. 建议补充的检查\n\n"
    "现有依据未提供具体检查项目，请按院内规范评估。\n\n"
    "### 4. 治疗原则与随访建议\n\n"
    "是否继续二甲双胍需结合肾功能与禁忌症由医生判断。\n\n"
    "## 用药与随访注意\n\n"
    "- **禁用**：阿莫西林、哌拉西林等青霉素类药物。\n"
    "- 如出现病情变化，请及时由医生线下评估。"
)


def chunk(content=None, tool_calls=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def tool_delta(index, call_id=None, name=None, arguments=None):
    return SimpleNamespace(
        index=index,
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def first_pass(reasoning="先查询患者与指南。", call_rag=True):
    chunks = [
        chunk(
            content=reasoning,
            tool_calls=[
                tool_delta(
                    0,
                    call_id="call_patient",
                    name="verify_patient_record",
                    arguments='{"query": "P1',
                )
            ],
        ),
        chunk(tool_calls=[tool_delta(0, arguments='001"}')]),
    ]
    if call_rag:
        chunks.append(
            chunk(
                tool_calls=[
                    tool_delta(
                        1,
                        call_id="call_rag",
                        name="search_medical_knowledge",
                        arguments='{"query": "糖尿病 二甲双胍 青霉素过敏"}',
                    )
                ]
            )
        )
    return chunks


def final_pass(*parts):
    return [chunk(content=part) for part in (parts or (DRAFT,))]


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat_stream(self, messages, tools=None):
        self.calls.append({"messages": list(messages), "tools": tools})
        if not self.responses:
            raise AssertionError("FakeLLM was called more times than expected")
        return iter(self.responses.pop(0))


class FakePatientPlugin:
    def __init__(self, rows=None, status="success"):
        if rows is None:
            rows = [
                {
                    "patient_id": "P1001",
                    "inpatient_no": "ZY20260001",
                    "name": "张三",
                    "age": 65,
                    "gender": "男",
                    "department": "内分泌科",
                    "bed_no": "12床",
                    "allergy": "青霉素过敏",
                    "diagnosis": "2型糖尿病",
                    "medication": "二甲双胍 0.5g bid",
                    "chief_complaint": "糖尿病合并发热、感染待查",
                }
            ]
        self.rows = rows
        self.status = status
        self.queries = []

    def to_tool_schema(self):
        return {"type": "function", "function": {"name": "verify_patient_record"}}

    def execute(self, query):
        self.queries.append(query)
        if self.status != "success":
            return {"status": self.status, "data": []}
        return {"status": "success", "data": self.rows}


class FakeRagPlugin:
    def __init__(self, results=None, status="success"):
        self.results = (
            results
            if results is not None
            else [
                "【2型糖尿病诊疗指南】 1. 一线用药：二甲双胍，若无禁忌症推荐作为首选。",
                "【青霉素过敏处理】 对青霉素过敏患者禁用阿莫西林、哌拉西林等。",
            ]
        )
        self.status = status
        self.queries = []

    def to_tool_schema(self):
        return {"type": "function", "function": {"name": "search_medical_knowledge"}}

    def execute(self, query):
        self.queries.append(query)
        if self.status != "success":
            return {"status": self.status, "results": [], "message": "未命中"}
        return {"status": "success", "results": self.results, "scores": [0.8] * len(self.results)}


class ContextAwareRagPlugin(FakeRagPlugin):
    """Only returns evidence when the query carries the prior diabetes context."""

    def execute(self, query):
        self.queries.append(query)
        if "糖尿病" in query or "二甲双胍" in query:
            return super().execute(query)
        return {
            "status": "not_found",
            "results": [],
            "scores": [],
            "message": "医学知识库未命中与问题直接相关的可引用依据",
        }


def parse_sse(payload: str) -> list[dict]:
    events = []
    for block in payload.replace("\r\n", "\n").split("\n\n"):
        data_lines = []
        event_name = None
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        event = json.loads("\n".join(data_lines))
        if event_name:
            assert event["type"] == event_name
        events.append(event)
    return events


class MedicalApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.temp_dir.name) / "patients.db"
        shutil.copyfile(DEFAULT_DB_PATH, cls.db_path)
        cls.env_patcher = patch.dict(
            os.environ,
            {
                "MEDICAL_DB_PATH": str(cls.db_path),
                "SMTP_HOST": "",
                "SMTP_USERNAME": "",
                "SMTP_PASSWORD": "",
            },
        )
        cls.env_patcher.start()
        cls.client = TestClient(app)
        doctors = cls.client.get("/api/doctors")
        assert doctors.status_code == 200

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.env_patcher.stop()
        cls.temp_dir.cleanup()

    def setUp(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("DELETE FROM diagnosis_records")
                conn.execute("DELETE FROM review_tasks")
                conn.execute("DELETE FROM notifications")
                conn.execute("DELETE FROM sqlite_sequence WHERE name = 'diagnosis_records'")
                conn.execute("DELETE FROM sqlite_sequence WHERE name = 'notifications'")

    def diagnosis_count(self) -> int:
        with closing(sqlite3.connect(self.db_path)) as conn:
            return conn.execute("SELECT COUNT(*) FROM diagnosis_records").fetchone()[0]

    def stream_task(
        self,
        *,
        question="请结合患者 P1001 的病情（青霉素过敏）给出建议。",
        doctor_id="D001",
        patient_id="P1001",
        thread_id=None,
        llm=None,
        patient_plugin=None,
        rag_plugin=None,
    ):
        llm = llm or FakeLLM([first_pass(), final_pass()])
        patient_plugin = patient_plugin or FakePatientPlugin()
        rag_plugin = rag_plugin or FakeRagPlugin()
        with (
            patch("app.services.consultation_service.get_llm", return_value=llm),
            patch(
                "app.services.consultation_service.get_plugins",
                return_value={
                    "verify_patient_record": patient_plugin,
                    "search_medical_knowledge": rag_plugin,
                },
            ),
        ):
            response = self.client.post(
                "/api/consultations/stream",
                json={
                    "question": question,
                    "doctor_id": doctor_id,
                    "patient_id": patient_id,
                    "thread_id": thread_id,
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/event-stream", response.headers["content-type"])
        events = parse_sse(response.text)
        return events, llm, patient_plugin, rag_plugin

    @staticmethod
    def done_of(events):
        done = [event for event in events if event["type"] == "done"]
        assert len(done) == 1, f"expected one done event, got {len(done)}"
        return done[0]

    def confirm_payload(self, task_id, **overrides):
        payload = {
            "task_id": task_id,
            "diagnosis_advice": DRAFT + "\n\n复核补充：已核对过敏史。",
            "confirmed": True,
            "doctor_id": "D001",
            "notify_email": False,
            "notify_in_app": False,
        }
        payload.update(overrides)
        return payload

    def test_health_separate_frontend_and_seeded_doctors(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")

        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('<div id="app"></div>', page.text)
        asset_match = re.search(r'src="(/assets/[^"]+\.js)"', page.text)
        self.assertIsNotNone(asset_match)
        asset = self.client.get(asset_match.group(1))
        self.assertEqual(asset.status_code, 200)
        self.assertIn("javascript", asset.headers["content-type"])

        main_source = (BASE_DIR / "app" / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("<!DOCTYPE html>", main_source)
        self.assertNotIn("HTMLResponse", main_source)

        doctors = self.client.get("/api/doctors").json()["doctors"]
        self.assertEqual([doctor["id"] for doctor in doctors], ["D001", "D002", "D003"])
        self.assertEqual(doctors[0]["email"], "li.doctor@hospital.example")
        self.assertIsNone(doctors[2]["email"])

    def test_patient_search_and_required_validation(self):
        by_id = self.client.get("/api/patients/search", params={"keyword": "P1001"})
        self.assertEqual(by_id.status_code, 200)
        self.assertEqual([row["patient_id"] for row in by_id.json()["results"]], ["P1001"])
        self.assertEqual(by_id.json()["results"][0]["allergy"], "青霉素过敏")

        by_department = self.client.get("/api/patients/search", params={"keyword": "内分泌"})
        self.assertEqual(len(by_department.json()["results"]), 1)
        literal_wildcard = self.client.get("/api/patients/search", params={"keyword": "%"})
        self.assertEqual(literal_wildcard.json()["results"], [])
        for keyword in ("", "   "):
            self.assertEqual(
                self.client.get("/api/patients/search", params={"keyword": keyword}).status_code,
                422,
            )

    def test_patient_and_record_search_pagination(self):
        rows = [
            (
                f"PX{index:03d}",
                f"ZY-PX{index:03d}",
                f"分页测试{index}",
                40 + index,
                "男" if index % 2 else "女",
                "测试科",
                f"0{index}床",
                "无",
                "测试诊断",
                "无",
                "分页测试",
            )
            for index in range(1, 6)
        ]
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.executemany(
                    """
                    INSERT INTO patients (
                        patient_id, inpatient_no, name, age, gender, department, bed_no,
                        allergy, diagnosis, medication, chief_complaint
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
        try:
            first = self.client.get(
                "/api/patients/search",
                params={"keyword": "分页测试", "page": 1, "page_size": 2},
            ).json()
            self.assertEqual((first["total"], first["page"], first["total_pages"]), (5, 1, 3))
            self.assertEqual(len(first["results"]), 2)
            last = self.client.get(
                "/api/patients/search",
                params={"keyword": "分页测试", "page": 99, "page_size": 2},
            ).json()
            self.assertEqual((last["page"], last["total_pages"]), (3, 3))
            self.assertEqual(len(last["results"]), 1)
            self.assertEqual(
                self.client.get(
                    "/api/patients/search", params={"keyword": "P1001", "page": 0}
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.get(
                    "/api/patients/search", params={"keyword": "P1001", "page_size": 51}
                ).status_code,
                422,
            )
        finally:
            with closing(sqlite3.connect(self.db_path)) as conn:
                with conn:
                    conn.execute("DELETE FROM patients WHERE patient_id LIKE 'PX%'")

        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                for index in range(7):
                    conn.execute(
                        """
                        INSERT INTO diagnosis_records (
                            patient_id, diagnosis_advice, confirmed_by, created_at
                        ) VALUES (?, ?, ?, ?)
                        """,
                        ("P1001", f"分页测试记录 {index}", "测试医生", "2026-12-21 23:00:00"),
                    )
        records = self.client.get(
            "/api/diagnoses/search",
            params={"keyword": "P1001", "page": 2, "page_size": 3},
        ).json()
        self.assertEqual((records["total"], records["page"], records["total_pages"]), (7, 2, 3))
        self.assertEqual(len(records["records"]), 3)
        self.assertIn("分页测试记录", records["records"][0]["diagnosis_advice"])
        self.assertEqual(
            self.client.get(
                "/api/diagnoses/search", params={"keyword": "P1001", "page_size": 0}
            ).status_code,
            422,
        )

    def test_notification_pagination_and_status_filters(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                for index in range(7):
                    conn.execute(
                        """
                        INSERT INTO notifications (
                            doctor_id, task_id, patient_id, channel, recipient, subject,
                            body, status, error_message, created_at, read_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "D001",
                            f"task-page-{index}",
                            "P1001",
                            "in_app",
                            "D001",
                            f"分页通知 {index}",
                            "通知正文",
                            "sent",
                            None,
                            "2026-12-21 23:10:00",
                            "2026-12-21 23:11:00" if index < 2 else None,
                        ),
                    )
        unread = self.client.get(
            "/api/doctors/D001/notifications",
            params={"status": "unread", "page": 1, "page_size": 3},
        ).json()
        self.assertEqual(
            (
                unread["total_count"],
                unread["unread_count"],
                unread["read_count"],
                unread["filtered_count"],
                unread["page"],
                unread["total_pages"],
            ),
            (7, 5, 2, 5, 1, 2),
        )
        self.assertEqual(len(unread["notifications"]), 3)
        unread_page2 = self.client.get(
            "/api/doctors/D001/notifications",
            params={"status": "unread", "page": 2, "page_size": 3},
        ).json()
        self.assertEqual((unread_page2["page"], len(unread_page2["notifications"])), (2, 2))
        read = self.client.get(
            "/api/doctors/D001/notifications",
            params={"status": "read", "page": 1, "page_size": 3},
        ).json()
        self.assertEqual((read["filtered_count"], read["total_pages"]), (2, 1))
        self.assertEqual(len(read["notifications"]), 2)
        self.assertTrue(all(item["read_at"] for item in read["notifications"]))
        self.assertEqual(
            self.client.get(
                "/api/doctors/D001/notifications", params={"status": "invalid"}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/api/doctors/D001/notifications", params={"page": 0}
            ).status_code,
            422,
        )

    def test_successful_workflow_streams_only_grounded_draft_and_creates_task(self):
        events, llm, patient_plugin, rag_plugin = self.stream_task()
        types = [event["type"] for event in events]
        self.assertIn("workflow", types)
        self.assertEqual(types[0], "workflow")
        self.assertIn("reset", types)
        self.assertEqual(types[-2:], ["evaluation", "done"])

        deltas = "".join(event["content"] for event in events if event["type"] == "delta")
        self.assertEqual(deltas, DRAFT)
        self.assertNotIn("先查询患者与指南", deltas)
        tool_starts = [event for event in events if event["type"] == "tool_start"]
        self.assertEqual(tool_starts[0]["name"], "verify_patient_record")
        self.assertEqual(tool_starts[0]["label"], "核验患者档案")
        self.assertLess(types.index("tool_start"), types.index("reset"))
        self.assertLess(types.index("reset"), types.index("delta"))

        workflow_snapshots = [event["steps"] for event in events if event["type"] == "workflow"]
        last_steps = {step["key"]: step["status"] for step in workflow_snapshots[-1]}
        self.assertEqual(last_steps["intake"], "done")
        self.assertEqual(last_steps["verify_patient"], "done")
        self.assertEqual(last_steps["retrieve_evidence"], "done")
        self.assertEqual(last_steps["boundary_gate"], "done")
        self.assertEqual(last_steps["generation"], "done")
        self.assertEqual(last_steps["evaluation"], "done")
        self.assertEqual(last_steps["human_review"], "waiting")
        self.assertEqual(last_steps["ehr_write"], "pending")
        self.assertEqual(last_steps["notify"], "pending")

        tool_ends = [event for event in events if event["type"] == "tool_end"]
        patient_ends = [event for event in tool_ends if event["name"] == "verify_patient_record"]
        rag_ends = [event for event in tool_ends if event["name"] == "search_medical_knowledge"]
        self.assertEqual(len(patient_ends), 2)
        self.assertTrue(
            patient_ends[0]["summary"].startswith("已核验患者：内分泌科-张三（ZY20260001）")
        )
        self.assertEqual(patient_ends[1]["summary"], "已找到 1 份患者档案")
        self.assertEqual(rag_ends[0]["summary"], "已命中 2 条相关知识库依据")

        done = self.done_of(events)
        self.assertTrue(done["need_human_confirm"])
        self.assertTrue(done["can_write_ehr"])
        self.assertTrue(done["evidence"]["sufficient"])
        self.assertTrue(done["evidence"]["patient_verified"])
        self.assertEqual(done["evidence"]["patient_id"], "P1001")
        self.assertEqual(done["evidence"]["knowledge_hits"], 2)
        self.assertIn("2型糖尿病诊疗指南", done["evidence"]["sources"])
        self.assertIsNone(done["boundary"])
        self.assertTrue(done["evaluation"]["pass"])
        self.assertTrue(done["evaluation"]["evidence_sufficient"])
        self.assertTrue(done["evaluation"]["can_write_ehr"])
        self.assertRegex(done["task_id"], r"^[a-f0-9]{32}$")

        task = get_review_task(done["task_id"])
        self.assertIsNotNone(task)
        self.assertEqual(task["status"], "awaiting_review")
        self.assertTrue(task["can_write_ehr"])
        self.assertEqual(task["doctor_id"], "D001")
        self.assertEqual(task["patient_id"], "P1001")
        self.assertEqual(self.diagnosis_count(), 0)

        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(len(llm.calls[0]["tools"]), 2)
        self.assertIsNone(llm.calls[1]["tools"])
        self.assertEqual(patient_plugin.queries, ["P1001"])
        self.assertIn("糖尿病", rag_plugin.queries[0])
        second_round = llm.calls[1]["messages"]
        self.assertTrue(any(message.get("tool_calls") for message in second_round))
        self.assertEqual(second_round[-1]["role"], "tool")

    def test_unbound_question_shows_patient_verification_failure_even_if_model_skips_it(self):
        first = [
            chunk(
                content="直接检索知识库。",
                tool_calls=[
                    tool_delta(
                        0,
                        "rag_1",
                        "search_medical_knowledge",
                        '{"query": "高血压 治疗"}',
                    )
                ],
            ),
            chunk(
                tool_calls=[
                    tool_delta(
                        1,
                        "rag_2",
                        "search_medical_knowledge",
                        '{"query": "高血压 用药"}',
                    )
                ]
            ),
        ]
        llm = FakeLLM([first])
        rag_plugin = FakeRagPlugin(results=[], status="not_found")
        events, llm, _, _ = self.stream_task(
            question="高血压怎么治疗",
            patient_id=None,
            llm=llm,
            rag_plugin=rag_plugin,
        )
        self.assertEqual(len(llm.calls), 1)
        tool_starts = [event for event in events if event["type"] == "tool_start"]
        tool_ends = [event for event in events if event["type"] == "tool_end"]
        self.assertEqual(
            [event["name"] for event in tool_starts],
            ["verify_patient_record", "search_medical_knowledge", "search_medical_knowledge"],
        )
        self.assertEqual(tool_ends[0]["name"], "verify_patient_record")
        self.assertEqual(tool_ends[0]["label"], "核验患者档案")
        self.assertEqual(tool_ends[0]["status"], "not_found")
        self.assertEqual(tool_ends[0]["summary"], "未选择患者档案，未完成身份核验")
        self.assertEqual(
            [event["name"] for event in tool_ends[1:]],
            ["search_medical_knowledge", "search_medical_knowledge"],
        )
        done = self.done_of(events)
        self.assertFalse(done["evidence"]["patient_verified"])
        self.assertEqual(done["evidence"]["knowledge_hits"], 0)
        self.assertIn("未检索到与问题匹配的已核验患者档案", done["evidence"]["issues"])
        self.assertIn("知识库未命中与本问题直接相关的指南或规范依据", done["evidence"]["issues"])
        self.assertEqual(done["boundary"]["code"], "insufficient_evidence")
        self.assertFalse(done["can_write_ehr"])

    def test_legacy_patient_tool_alias_maps_to_doctor_facing_tool(self):
        legacy_first = [
            chunk(
                content="核验患者档案并检索指南。",
                tool_calls=[
                    tool_delta(
                        0,
                        "legacy_patient",
                        "query_patient_info",
                        '{"query": "P1001"}',
                    )
                ],
            ),
            chunk(
                tool_calls=[
                    tool_delta(
                        1,
                        "legacy_rag",
                        "search_medical_knowledge",
                        '{"query": "糖尿病 二甲双胍 青霉素过敏"}',
                    )
                ]
            ),
        ]
        events, _, _, _ = self.stream_task(llm=FakeLLM([legacy_first, final_pass()]))
        tool_names = [event["name"] for event in events if event["type"] == "tool_start"]
        self.assertIn("verify_patient_record", tool_names)
        self.assertNotIn("query_patient_info", tool_names)
        patient_labels = [
            event["label"]
            for event in events
            if event["type"] == "tool_start" and event["name"] == "verify_patient_record"
        ]
        self.assertIn("核验患者档案", patient_labels)
        self.assertTrue(self.done_of(events)["can_write_ehr"])

    def test_raw_tool_names_are_replaced_in_streamed_and_stored_answer(self):
        raw_parts = (
            DRAFT + "\n\n说明：verify_",
            "patient_record 与 search_medical_",
            "knowledge 已完成。",
        )
        events, _, _, _ = self.stream_task(
            llm=FakeLLM([first_pass(), final_pass(*raw_parts)])
        )
        answer = "".join(event["content"] for event in events if event["type"] == "delta")
        for raw_name in ("verify_patient_record", "query_patient_info", "search_medical_knowledge"):
            self.assertNotIn(raw_name, answer)
        self.assertIn("核验患者档案", answer)
        self.assertIn("检索医学指南", answer)
        done = self.done_of(events)
        self.assertTrue(done["can_write_ehr"])
        self.assertEqual(get_review_task(done["task_id"])["answer"], answer)

    def test_followup_same_patient_inherits_thread_and_retrieves_with_context(self):
        first_question = "请结合患者 P1001 的病情（2型糖尿病、二甲双胍、青霉素过敏）给出建议。"
        events1, _, _, _ = self.stream_task(
            question=first_question, patient_id="P1001", doctor_id="D001"
        )
        done1 = self.done_of(events1)
        thread_id = done1["thread_id"]
        self.assertRegex(thread_id, r"^[a-f0-9]{32}$")
        self.assertEqual(done1["context_turns"], 0)
        self.assertEqual(get_review_task(done1["task_id"])["thread_id"], thread_id)
        thread_event1 = next(event for event in events1 if event["type"] == "thread")
        self.assertEqual(thread_event1["turn_count"], 0)
        self.assertEqual(thread_event1["history"], [])

        followup_question = "其他的方案"
        followup_draft = (
            "## 患者信息\n\n- 延续上一轮已核验患者：张三（P1001）。\n\n"
            "## 指南依据\n\n- 沿用已命中的知识库依据：【2型糖尿病诊疗指南】。\n\n"
            "## 临床诊断建议\n\n### 备选方案讨论\n\n"
            "- 现有依据仅涵盖二甲双胍一线用药等条文，其他方案需由医生结合院内规范讨论。\n\n"
            "## 用药与随访注意\n\n- 任何调整均需由医生结合肾功能、禁忌症与患者情况决定。\n"
        )
        model_first = [
            chunk(
                content="续接上文检索。",
                tool_calls=[
                    tool_delta(
                        0,
                        "rag_followup",
                        "search_medical_knowledge",
                        '{"query": "其他的方案"}',
                    )
                ],
            )
        ]
        llm2 = FakeLLM([model_first, final_pass(followup_draft)])
        rag2 = ContextAwareRagPlugin()
        events2, llm2, _, rag2 = self.stream_task(
            question=followup_question,
            patient_id="P1001",
            doctor_id="D001",
            thread_id=thread_id,
            llm=llm2,
            rag_plugin=rag2,
        )

        thread_event2 = next(event for event in events2 if event["type"] == "thread")
        self.assertEqual(thread_event2["thread_id"], thread_id)
        self.assertEqual(thread_event2["turn_count"], 1)
        self.assertEqual(thread_event2["history"], [{"question": first_question}])

        # The model receives the prior question and prior draft before the follow-up.
        first_call_messages = llm2.calls[0]["messages"]
        user_contents = [str(m.get("content") or "") for m in first_call_messages if m["role"] == "user"]
        assistant_contents = [
            str(m.get("content") or "") for m in first_call_messages if m["role"] == "assistant"
        ]
        self.assertIn(first_question, user_contents)
        self.assertIn(followup_question, user_contents)
        self.assertTrue(any(DRAFT[:50] in content for content in assistant_contents))

        # The generic follow-up first misses; the orchestration then enriches retrieval
        # with the prior thread context and reuses the same evidence gate.
        self.assertEqual(rag2.queries[0], "其他的方案")
        self.assertGreaterEqual(len(rag2.queries), 2)
        self.assertIn(first_question, rag2.queries[-1])
        self.assertIn(followup_question, rag2.queries[-1])
        rag_ends = [
            event
            for event in events2
            if event["type"] == "tool_end" and event["name"] == "search_medical_knowledge"
        ]
        self.assertEqual([event["status"] for event in rag_ends], ["not_found", "success"])
        self.assertEqual(rag_ends[-1]["summary"], "已命中 2 条相关知识库依据")

        done2 = self.done_of(events2)
        self.assertEqual(done2["thread_id"], thread_id)
        self.assertEqual(done2["context_turns"], 1)
        self.assertTrue(done2["evidence"]["sufficient"])
        self.assertEqual(done2["evidence"]["knowledge_hits"], 2)
        self.assertTrue(done2["can_write_ehr"])
        self.assertTrue(done2["evaluation"]["pass"])
        self.assertEqual(get_review_task(done2["task_id"])["thread_id"], thread_id)
        answer2 = "".join(event["content"] for event in events2 if event["type"] == "delta")
        self.assertEqual(answer2, followup_draft)

    def test_thread_is_not_reused_for_another_patient_or_doctor(self):
        first_question = "请结合患者 P1001 的病情（2型糖尿病、二甲双胍、青霉素过敏）给出建议。"
        events1, _, _, _ = self.stream_task(
            question=first_question, patient_id="P1001", doctor_id="D001"
        )
        original_thread = self.done_of(events1)["thread_id"]

        other_patient_events, _, _, _ = self.stream_task(
            question="请给出建议",
            patient_id="P1002",
            doctor_id="D001",
            thread_id=original_thread,
        )
        other_patient_done = self.done_of(other_patient_events)
        self.assertNotEqual(other_patient_done["thread_id"], original_thread)
        self.assertEqual(other_patient_done["context_turns"], 0)
        thread_event = next(
            event for event in other_patient_events if event["type"] == "thread"
        )
        self.assertEqual(thread_event["history"], [])

        other_doctor_events, _, _, _ = self.stream_task(
            question="请给出建议",
            patient_id="P1001",
            doctor_id="D002",
            thread_id=original_thread,
        )
        other_doctor_done = self.done_of(other_doctor_events)
        self.assertNotEqual(other_doctor_done["thread_id"], original_thread)
        self.assertEqual(other_doctor_done["context_turns"], 0)

    def test_blocked_turn_is_not_in_memory_and_generic_followup_uses_only_passed_context(self):
        first_question = "请结合患者 P1001 的病情（2型糖尿病、二甲双胍、青霉素过敏）给出建议。"
        events1, _, _, _ = self.stream_task(
            question=first_question, patient_id="P1001", doctor_id="D001"
        )
        original_thread = self.done_of(events1)["thread_id"]

        # A new, unsupported topic carries its own anchors and must be blocked
        # without triggering contextual retrieval or entering patient memory.
        blocked_first = [
            chunk(
                content="检索高血压指南。",
                tool_calls=[
                    tool_delta(
                        0,
                        "rag_htn",
                        "search_medical_knowledge",
                        '{"query": "高血压怎么处理"}',
                    )
                ],
            )
        ]
        blocked_llm = FakeLLM([blocked_first])
        blocked_rag = ContextAwareRagPlugin()
        blocked_events, blocked_llm, _, blocked_rag = self.stream_task(
            question="高血压怎么处理",
            patient_id="P1001",
            doctor_id="D001",
            thread_id=original_thread,
            llm=blocked_llm,
            rag_plugin=blocked_rag,
        )
        self.assertEqual(len(blocked_llm.calls), 1)
        self.assertEqual(blocked_rag.queries, ["高血压怎么处理"])
        blocked_done = self.done_of(blocked_events)
        self.assertFalse(blocked_done["can_write_ehr"])
        self.assertEqual(blocked_done["boundary"]["code"], "insufficient_evidence")
        self.assertEqual(get_review_task(blocked_done["task_id"])["thread_id"], original_thread)

        # A generic follow-up has no topic anchors of its own. The orchestration
        # must enrich retrieval from the passed turn only, not from the blocked one.
        generic_first = [
            chunk(
                content="沿用已通过的上文。",
                tool_calls=[
                    tool_delta(
                        0,
                        "rag_generic",
                        "search_medical_knowledge",
                        '{"query": "好的治疗方案"}',
                    )
                ],
            )
        ]
        generic_llm = FakeLLM([generic_first, final_pass()])
        generic_rag = ContextAwareRagPlugin()
        generic_events, generic_llm, _, generic_rag = self.stream_task(
            question="好的治疗方案",
            patient_id="P1001",
            doctor_id="D001",
            thread_id=original_thread,
            llm=generic_llm,
            rag_plugin=generic_rag,
        )
        thread_event = next(event for event in generic_events if event["type"] == "thread")
        self.assertEqual(thread_event["thread_id"], original_thread)
        self.assertEqual(thread_event["turn_count"], 1)
        self.assertEqual(thread_event["history"], [{"question": first_question}])
        self.assertEqual(generic_rag.queries[0], "好的治疗方案")
        self.assertGreaterEqual(len(generic_rag.queries), 2)
        self.assertIn(first_question, generic_rag.queries[-1])
        self.assertNotIn("高血压怎么处理", generic_rag.queries[-1])
        generic_done = self.done_of(generic_events)
        self.assertTrue(generic_done["evidence"]["sufficient"])
        self.assertTrue(generic_done["can_write_ehr"])
        self.assertEqual(generic_done["context_turns"], 1)
        self.assertEqual(generic_done["thread_id"], original_thread)

    def test_no_knowledge_match_blocks_generation_and_write(self):
        rag_plugin = FakeRagPlugin(results=[], status="not_found")
        llm = FakeLLM([first_pass(call_rag=True)])
        events, llm, _, _ = self.stream_task(llm=llm, rag_plugin=rag_plugin)
        types = [event["type"] for event in events]
        self.assertEqual(len(llm.calls), 1, "the model must not generate a draft without evidence")
        self.assertTrue(
            any(event["type"] == "status" and event["stage"] == "boundary" for event in events)
        )
        self.assertIn("evaluation", types)

        answer = "".join(event["content"] for event in events if event["type"] == "delta")
        self.assertIn("未命中", answer)
        self.assertIn("安全边界：证据不足", answer)
        self.assertNotIn("阿莫西林", answer)
        done = self.done_of(events)
        self.assertFalse(done["need_human_confirm"])
        self.assertFalse(done["can_write_ehr"])
        self.assertFalse(done["evidence"]["sufficient"])
        self.assertTrue(done["evidence"]["patient_verified"])
        self.assertEqual(done["evidence"]["knowledge_hits"], 0)
        self.assertEqual(done["boundary"]["code"], "insufficient_evidence")
        self.assertIn("知识库未命中", done["boundary"]["message"])
        self.assertTrue(done["evaluation"]["blocked"])
        self.assertFalse(done["evaluation"]["pass"])

        task = get_review_task(done["task_id"])
        self.assertEqual(task["status"], "blocked_by_evidence")
        self.assertFalse(task["can_write_ehr"])

        blocked = self.client.post(
            "/api/diagnoses/confirm", json=self.confirm_payload(done["task_id"])
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("安全边界", blocked.json()["detail"])
        self.assertEqual(self.diagnosis_count(), 0)

    def test_unknown_patient_blocks_evidence_and_ehr_write(self):
        patient_plugin = FakePatientPlugin(rows=[], status="not_found")
        events, llm, _, _ = self.stream_task(
            patient_id="P9999",
            patient_plugin=patient_plugin,
        )
        self.assertEqual(len(llm.calls), 1)
        self.assertIn(
            "verify_patient_record",
            [event["name"] for event in events if event["type"] == "tool_start"],
        )
        answer = "".join(event["content"] for event in events if event["type"] == "delta")
        self.assertIn("未完成核验", answer)
        self.assertIn("不生成具体诊断", answer)
        done = self.done_of(events)
        self.assertFalse(done["evidence"]["patient_verified"])
        self.assertFalse(done["can_write_ehr"])
        self.assertEqual(done["boundary"]["code"], "insufficient_evidence")
        self.assertIn("未检索到与问题匹配的已核验患者档案", done["boundary"]["message"])
        blocked = self.client.post(
            "/api/diagnoses/confirm", json=self.confirm_payload(done["task_id"], patient_id="P1001")
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.diagnosis_count(), 0)

    def test_evaluation_failure_blocks_write_even_with_evidence(self):
        unsafe_draft = DRAFT.replace("**禁用**：阿莫西林、哌拉西林等青霉素类药物。", "推荐口服阿莫西林治疗。")
        llm = FakeLLM([first_pass(), final_pass(unsafe_draft)])
        events, _, _, _ = self.stream_task(llm=llm)
        done = self.done_of(events)
        self.assertTrue(done["evidence"]["sufficient"])
        self.assertFalse(done["evaluation"]["pass"])
        self.assertFalse(done["can_write_ehr"])
        self.assertFalse(done["need_human_confirm"])
        self.assertEqual(done["boundary"]["code"], "evaluation_failed")
        self.assertTrue(any("严重医疗错误" in issue for issue in done["evaluation"]["issues"]))
        task = get_review_task(done["task_id"])
        self.assertEqual(task["status"], "blocked_by_evaluation")

        rejected = self.client.post(
            "/api/diagnoses/confirm", json=self.confirm_payload(done["task_id"])
        )
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(self.diagnosis_count(), 0)

    def test_confirm_requires_valid_task_doctor_and_fields(self):
        events, _, _, _ = self.stream_task()
        task_id = self.done_of(events)["task_id"]
        base = self.confirm_payload(task_id)

        cases = [
            {key: value for key, value in base.items() if key != "task_id"},
            {**base, "doctor_id": "   "},
            {**base, "diagnosis_advice": "   "},
        ]
        for payload in cases:
            self.assertEqual(
                self.client.post("/api/diagnoses/confirm", json=payload).status_code, 422
            )
        self.assertEqual(
            self.client.post("/api/diagnoses/confirm", json={**base, "task_id": "missing"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/api/diagnoses/confirm", json={**base, "doctor_id": "D999"}).status_code,
            404,
        )

        cancelled = self.client.post(
            "/api/diagnoses/confirm", json={**base, "confirmed": False}
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(get_review_task(task_id)["status"], "awaiting_review")
        self.assertEqual(self.diagnosis_count(), 0)

    def test_confirmation_persists_ehr_and_sends_in_app_notification(self):
        events, _, _, _ = self.stream_task()
        task_id = self.done_of(events)["task_id"]
        payload = self.confirm_payload(
            task_id, notify_email=True, notify_in_app=True
        )
        response = self.client.post("/api/diagnoses/confirm", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "confirmed_and_saved")
        self.assertEqual(body["task_status"], "completed")
        self.assertEqual(body["task_id"], task_id)
        self.assertEqual(body["patient_id"], "P1001")
        self.assertEqual(body["patient"]["department"], "内分泌科")
        self.assertEqual(body["patient"]["inpatient_no"], "ZY20260001")
        self.assertEqual(body["reviewer"], "李医生")
        self.assertEqual(body["doctor"]["id"], "D001")
        self.assertEqual(body["writer_result"]["confirmed_by"], "李医生")
        self.assertEqual(body["workflow"]["ehr_write"], "done")
        self.assertEqual(body["workflow"]["notify"], "warning")

        notifications = {item["channel"]: item for item in body["notifications"]}
        self.assertEqual(notifications["email"]["status"], "not_configured")
        self.assertIn("SMTP", notifications["email"]["message"])
        self.assertEqual(notifications["email"]["recipient"], "li.doctor@hospital.example")
        self.assertEqual(notifications["in_app"]["status"], "sent")
        self.assertEqual(notifications["in_app"]["message"], "站内消息已送达您的消息中心")
        self.assertEqual(self.diagnosis_count(), 1)

        task = get_review_task(task_id)
        self.assertEqual(task["status"], "written")
        self.assertEqual(task["written_record_id"], body["writer_result"]["record_id"])
        self.assertIn("复核补充", task["answer"])

        records = self.client.get("/api/diagnoses/search", params={"keyword": "张三"}).json()["records"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["confirmed_by"], "李医生")
        self.assertIn("复核补充", records[0]["diagnosis_advice"])
        self.assertEqual(records[0]["patient_name"], "张三")

        inbox = self.client.get("/api/doctors/D001/notifications").json()
        self.assertEqual(inbox["total_count"], 1)
        self.assertEqual(inbox["unread_count"], 1)
        self.assertEqual(inbox["read_count"], 0)
        self.assertEqual(len(inbox["notifications"]), 1)
        self.assertEqual(inbox["notifications"][0]["channel"], "in_app")
        self.assertIn("内分泌科-张三（ZY20260001）", inbox["notifications"][0]["subject"])
        self.assertIn("患者：内分泌科-张三（ZY20260001）", inbox["notifications"][0]["body"])
        self.assertIn("复核补充", inbox["notifications"][0]["body"])
        self.assertIsNone(inbox["notifications"][0]["read_at"])

        with closing(sqlite3.connect(self.db_path)) as conn:
            audit = conn.execute(
                "SELECT channel, status, recipient, error_message FROM notifications ORDER BY id"
            ).fetchall()
        self.assertEqual(
            audit,
            [
                ("email", "not_configured", "li.doctor@hospital.example", notifications["email"]["message"]),
                ("in_app", "sent", "D001", None),
            ],
        )

        marked = self.client.post("/api/doctors/D001/notifications/read")
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(marked.json()["updated"], 1)
        self.assertEqual(marked.json()["unread_count"], 0)
        self.assertEqual(marked.json()["total_count"], 1)
        self.assertEqual(marked.json()["read_count"], 1)
        inbox_after_read = self.client.get("/api/doctors/D001/notifications").json()
        self.assertEqual(inbox_after_read["unread_count"], 0)
        self.assertEqual(inbox_after_read["total_count"], 1)
        self.assertEqual(inbox_after_read["read_count"], 1)
        self.assertEqual(len(inbox_after_read["notifications"]), 1)
        self.assertIsNotNone(inbox_after_read["notifications"][0]["read_at"])

        duplicate = self.client.post("/api/diagnoses/confirm", json=payload)
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("请勿重复提交", duplicate.json()["detail"])
        self.assertEqual(self.diagnosis_count(), 1)

    def test_single_notification_mark_read_keeps_total_and_read_counts(self):
        for _ in range(2):
            events, _, _, _ = self.stream_task()
            task_id = self.done_of(events)["task_id"]
            response = self.client.post(
                "/api/diagnoses/confirm",
                json=self.confirm_payload(task_id, notify_in_app=True),
            )
            self.assertEqual(response.status_code, 200, response.text)

        inbox = self.client.get("/api/doctors/D001/notifications").json()
        self.assertEqual((inbox["total_count"], inbox["unread_count"], inbox["read_count"]), (2, 2, 0))
        first_id = inbox["notifications"][0]["id"]

        marked = self.client.post(f"/api/doctors/D001/notifications/{first_id}/read")
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(marked.json()["updated"], 1)
        self.assertEqual(
            (marked.json()["total_count"], marked.json()["unread_count"], marked.json()["read_count"]),
            (2, 1, 1),
        )

        inbox = self.client.get("/api/doctors/D001/notifications").json()
        self.assertEqual(len(inbox["notifications"]), 2)
        self.assertEqual((inbox["total_count"], inbox["unread_count"], inbox["read_count"]), (2, 1, 1))
        self.assertEqual(sum(1 for item in inbox["notifications"] if item["read_at"]), 1)

        idempotent = self.client.post(f"/api/doctors/D001/notifications/{first_id}/read")
        self.assertEqual(idempotent.status_code, 200)
        self.assertEqual(idempotent.json()["updated"], 0)
        self.assertEqual(idempotent.json()["read_count"], 1)

        # Another doctor cannot mark this doctor's message as read.
        foreign = self.client.post(f"/api/doctors/D002/notifications/{first_id}/read")
        self.assertEqual(foreign.status_code, 200)
        self.assertEqual(foreign.json()["updated"], 0)
        self.assertEqual(
            self.client.get("/api/doctors/D001/notifications").json()["unread_count"], 1
        )

    def test_doctor_without_email_gets_unavailable_email_status(self):
        events, _, _, _ = self.stream_task(doctor_id="D003")
        task_id = self.done_of(events)["task_id"]
        response = self.client.post(
            "/api/diagnoses/confirm",
            json=self.confirm_payload(
                task_id, doctor_id="D003", notify_email=True, notify_in_app=False
            ),
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["reviewer"], "王医生")
        outcomes = {item["channel"]: item for item in body["notifications"]}
        self.assertEqual(outcomes["email"]["status"], "unavailable")
        self.assertIn("未登记邮箱", outcomes["email"]["message"])
        self.assertEqual(outcomes["in_app"]["status"], "not_requested")
        inbox = self.client.get("/api/doctors/D003/notifications").json()
        self.assertEqual(inbox["notifications"], [])
        self.assertEqual(self.diagnosis_count(), 1)

    def test_email_delivery_success_and_failure_are_reported_honestly(self):
        task = {"id": "task-mail-1", "patient_id": "P1001"}
        doctor = {
            "id": "D001",
            "name": "李医生",
            "email": "li.doctor@hospital.example",
        }
        patient = {
            "patient_id": "P1001",
            "name": "张三",
            "inpatient_no": "ZY20260001",
            "department": "内分泌科",
            "bed_no": "12床",
            "allergy": "青霉素过敏",
        }
        writer = {"record_id": 42, "created_at": "2026-12-21 22:00:00"}
        sent = {}

        def fake_deliver(message: EmailMessage, settings):
            sent["message"] = message
            sent["settings"] = settings

        with (
            patch.dict(
                os.environ,
                {
                    "SMTP_HOST": "smtp.test.local",
                    "SMTP_PORT": "587",
                    "SMTP_USERNAME": "mailer@test.local",
                    "SMTP_PASSWORD": "test-only-password",
                    "SMTP_FROM": "mailer@test.local",
                },
            ),
            patch.object(notification_service, "_deliver_smtp", side_effect=fake_deliver),
        ):
            result = notification_service.send_review_email(
                task=task, doctor=doctor, patient=patient, advice=DRAFT, writer_result=writer
            )
        self.assertEqual(result["status"], "sent")
        self.assertIn("li.doctor@hospital.example", result["message"])
        self.assertEqual(sent["settings"].host, "smtp.test.local")
        message = sent["message"]
        self.assertEqual(message["To"], "li.doctor@hospital.example")
        self.assertIn("诊断建议审核完成", message["Subject"])
        self.assertIn("内分泌科-张三（ZY20260001）", message["Subject"])
        self.assertIn("李医生", message.get_body(preferencelist=("plain",)).get_content())
        self.assertIn("text/html", [part.get_content_type() for part in message.walk()])
        html_body = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("诊断建议已审核并写入电子病历", html_body)
        self.assertIn("内分泌科-张三（ZY20260001）", html_body)
        self.assertIn("青霉素过敏", html_body)
        self.assertIn("禁用", html_body)
        plain_body = message.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("审核任务编号：task-mail-1", plain_body)
        self.assertIn("阿莫西林", plain_body)

        with (
            patch.dict(os.environ, {"SMTP_HOST": "smtp.test.local"}),
            patch.object(
                notification_service,
                "_deliver_smtp",
                side_effect=OSError("internal SMTP credentials rejected"),
            ),
        ):
            failed = notification_service.send_review_email(
                task=task, doctor=doctor, patient=patient, advice=DRAFT, writer_result=writer
            )
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn("credentials", failed["message"])
        self.assertIn("审核记录已保存", failed["message"])

    def test_non_streaming_and_legacy_aliases_still_return_tasks(self):
        responses = [
            first_pass(),
            final_pass(),
            first_pass(),
            final_pass(),
        ]
        llm = FakeLLM(responses)
        with (
            patch("app.services.consultation_service.get_llm", return_value=llm),
            patch(
                "app.services.consultation_service.get_plugins",
                return_value={
                    "verify_patient_record": FakePatientPlugin(),
                    "search_medical_knowledge": FakeRagPlugin(),
                },
            ),
        ):
            response = self.client.post(
                "/api/consultations",
                json={"question": "请结合患者 P1001 的病情给出建议。", "doctor_id": "D001"},
            )
            legacy = self.client.post(
                "/chat", json={"question": "请结合患者 P1001 的病情给出建议。"}
            )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["answer"], DRAFT)
        self.assertTrue(body["can_write_ehr"])
        self.assertTrue(body["need_human_confirm"])
        self.assertRegex(body["task_id"], r"^[a-f0-9]{32}$")
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.json()["answer"], DRAFT)
        self.assertRegex(legacy.json()["task_id"], r"^[a-f0-9]{32}$")

        legacy_search = self.client.get("/patients/search", params={"keyword": "P1002"})
        self.assertEqual(legacy_search.status_code, 200)
        self.assertEqual(legacy_search.json()["results"][0]["name"], "李四")

    def test_required_question_validation_and_safe_config_error(self):
        for value in ("", "   "):
            invalid = self.client.post("/api/consultations/stream", json={"question": value})
            self.assertEqual(invalid.status_code, 422)
        too_long = self.client.post("/api/consultations", json={"question": "问" * 4001})
        self.assertEqual(too_long.status_code, 422)

        with patch(
            "app.services.consultation_service.get_llm",
            side_effect=LLMConfigurationError("DEEPSEEK_API_KEY 未配置"),
        ):
            response = self.client.post(
                "/api/consultations/stream", json={"question": "请评估患者病情"}
            )
        self.assertEqual(response.status_code, 200)
        events = parse_sse(response.text)
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["code"], "llm_not_configured")
        self.assertNotIn("DEEPSEEK_API_KEY", events[-1]["message"])

    def test_review_task_history_is_paginated_filtered_and_doctor_scoped(self):
        statuses = [
            "awaiting_review",
            "written",
            "blocked_by_evidence",
            "awaiting_review",
            "written",
            "blocked_by_evidence",
            "awaiting_review",
        ]
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                for index, status_value in enumerate(statuses):
                    doctor_id = "D001" if index < 6 else "D002"
                    if status_value == "blocked_by_evidence":
                        evaluation = {
                            "score": 0.0,
                            "pass": False,
                            "blocked": True,
                            "scoring": {
                                "kind": "not_scored",
                                "grade": "—",
                                "grade_label": "未评分 · 已阻断",
                            },
                        }
                    else:
                        evaluation = {
                            "score": 1.0,
                            "pass": True,
                            "scoring": {"grade": "A", "grade_label": "高可信"},
                        }
                    conn.execute(
                        """
                        INSERT INTO review_tasks (
                            id, thread_id, doctor_id, patient_id, question, answer, status,
                            can_write_ehr, evaluation_json, evidence_json, created_at,
                            updated_at, written_record_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"task-history-{index}",
                            f"thread-{index}",
                            doctor_id,
                            "P1001",
                            f"分页任务问题 {index}：请结合患者 P1001 的病情给出建议。",
                            DRAFT,
                            status_value,
                            int(status_value == "awaiting_review"),
                            json.dumps(evaluation, ensure_ascii=False),
                            "{}",
                            f"2026-12-22 10:0{index}:00",
                            f"2026-12-22 10:0{index}:00",
                            7 if status_value == "written" else None,
                        ),
                    )

        first = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "page": 1, "page_size": 4},
        ).json()
        self.assertEqual((first["total"], first["page"], first["total_pages"]), (6, 1, 2))
        self.assertEqual(len(first["tasks"]), 4)
        self.assertEqual(first["tasks"][0]["id"], "task-history-5", "newest task must come first")
        self.assertEqual(first["counts"]["all"], 6)
        self.assertEqual(first["status"], "all")
        summary = first["tasks"][0]
        self.assertEqual(summary["patient_name"], "张三")
        self.assertEqual(summary["status_tone"], "blocked")
        self.assertIsNone(summary["credibility"])
        self.assertNotIn("answer", summary)
        self.assertEqual(summary["question_length"], len(f"分页任务问题 5：请结合患者 P1001 的病情给出建议。"))
        self.assertTrue(summary["question_preview"].startswith("分页任务问题 5"))

        second = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "page": 2, "page_size": 4},
        ).json()
        self.assertEqual(len(second["tasks"]), 2)
        self.assertEqual(second["page"], 2)
        clamped = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "page": 99, "page_size": 4},
        ).json()
        self.assertEqual((clamped["page"], clamped["total_pages"]), (2, 2))

        awaiting = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "status": "awaiting_review", "page_size": 1},
        ).json()
        self.assertEqual((awaiting["total"], awaiting["total_pages"]), (2, 2))
        self.assertEqual(len(awaiting["tasks"]), 1)
        self.assertEqual(awaiting["tasks"][0]["status_tone"], "waiting")
        self.assertEqual(awaiting["counts"]["all"], 6)
        self.assertEqual(awaiting["counts"]["awaiting_review"], 2)

        written = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "status": "written"},
        ).json()
        self.assertEqual(written["total"], 2)
        self.assertTrue(all(task["status_tone"] == "written" for task in written["tasks"]))
        self.assertEqual(written["tasks"][0]["written_record_id"], 7)
        self.assertEqual(written["tasks"][0]["credibility"]["score"], 100)
        self.assertEqual(written["tasks"][0]["credibility"]["grade"], "A")
        self.assertTrue(written["tasks"][0]["credibility"]["pass"])

        blocked = self.client.get(
            "/api/diagnoses/tasks",
            params={"doctor_id": "D001", "status": "blocked"},
        ).json()
        self.assertEqual(blocked["total"], 2)
        self.assertTrue(all(task["status_tone"] == "blocked" for task in blocked["tasks"]))
        self.assertTrue(all(task["credibility"] is None for task in blocked["tasks"]))

        other_doctor = self.client.get(
            "/api/diagnoses/tasks", params={"doctor_id": "D002"}
        ).json()
        self.assertEqual((other_doctor["total"], other_doctor["tasks"][0]["id"]), (1, "task-history-6"))
        everyone = self.client.get("/api/diagnoses/tasks").json()
        self.assertEqual(everyone["total"], 7)

        for params in (
            {"page": 0},
            {"page_size": 51},
            {"status": "unknown"},
        ):
            invalid = self.client.get("/api/diagnoses/tasks", params=params)
            self.assertEqual(invalid.status_code, 422, params)

    def test_workflow_emits_step_activity_for_clickable_details(self):
        events, _, _, _ = self.stream_task()
        activities = [event for event in events if event["type"] == "step_activity"]
        self.assertTrue(activities)
        allowed_steps = {
            "intake",
            "verify_patient",
            "retrieve_evidence",
            "boundary_gate",
            "generation",
            "evaluation",
            "human_review",
            "ehr_write",
            "notify",
        }
        for item in activities:
            self.assertIn(item["step"], allowed_steps)
            self.assertTrue(item["title"].strip())
            self.assertIsInstance(item["detail"], str)
            self.assertIn(item["status"], {"info", "done", "active", "blocked", "warning"})
        self.assertTrue(
            {"intake", "verify_patient", "retrieve_evidence", "boundary_gate", "generation", "evaluation", "human_review"}
            <= {item["step"] for item in activities}
        )
        intake = next(item for item in activities if item["step"] == "intake")
        self.assertIn("个字符", intake["detail"])
        retrieval = [item for item in activities if item["step"] == "retrieve_evidence"]
        self.assertTrue(any("检索词" in item["detail"] and "命中 2 条" in item["detail"] for item in retrieval))
        self.assertTrue(any("2型糖尿病诊疗指南" in item["detail"] for item in retrieval))
        evaluation_item = next(
            item
            for item in activities
            if item["step"] == "evaluation" and "可信度评分" in item["title"]
        )
        self.assertIn("100 / 100", evaluation_item["title"])
        self.assertIn("A 级", evaluation_item["title"])
        boundary_item = next(item for item in activities if item["step"] == "boundary_gate")
        self.assertEqual(boundary_item["status"], "done")

    def test_blocked_workflows_record_gate_reasons_and_skip_downstream_steps(self):
        events, _, _, _ = self.stream_task(
            rag_plugin=FakeRagPlugin(results=[], status="not_found"),
            llm=FakeLLM([first_pass(call_rag=True)]),
        )
        activities = [event for event in events if event["type"] == "step_activity"]
        gate = next(item for item in activities if item["step"] == "boundary_gate")
        self.assertEqual(gate["status"], "blocked")
        self.assertIn("知识库未命中", gate["detail"])
        last_steps = {
            step["key"]: step["status"]
            for step in [event for event in events if event["type"] == "workflow"][-1]["steps"]
        }
        for key in ("generation", "evaluation", "human_review", "ehr_write", "notify"):
            self.assertEqual(last_steps[key], "skipped", key)
        done = self.done_of(events)
        scored = done["evaluation"]["scoring"]
        self.assertEqual(scored["kind"], "not_scored")
        self.assertTrue(scored["blocked"])
        self.assertEqual(scored["max_points"], 100)
        self.assertFalse(scored["pass"])

    def test_failed_evaluation_activity_explains_veto_and_next_steps_are_skipped(self):
        unsafe_draft = DRAFT.replace(
            "- **禁用**：阿莫西林、哌拉西林等青霉素类药物。",
            "- 推荐口服阿莫西林治疗。",
        )
        events, _, _, _ = self.stream_task(llm=FakeLLM([first_pass(), final_pass(unsafe_draft)]))
        activities = [event for event in events if event["type"] == "step_activity"]
        veto = next(
            item
            for item in activities
            if item["step"] == "evaluation" and "可信度评分" in item["title"]
        )
        self.assertEqual(veto["status"], "blocked")
        self.assertIn("0 / 100", veto["title"])
        self.assertIn("D 级", veto["title"])
        self.assertIn("一票否决", veto["detail"])
        last_steps = {
            step["key"]: step["status"]
            for step in [event for event in events if event["type"] == "workflow"][-1]["steps"]
        }
        for key in ("human_review", "ehr_write", "notify"):
            self.assertEqual(last_steps[key], "skipped", key)
        self.assertEqual(last_steps["evaluation"], "blocked")


class DummyEmbedder:
    def encode(self, text, normalize_embeddings=False):
        return SimpleNamespace(tolist=lambda: [0.1, 0.2])


class DummyCollection:
    def __init__(self, documents, distances):
        self.documents = documents
        self.distances = distances

    def count(self):
        return len(self.documents)

    def query(self, **kwargs):
        return {"documents": [self.documents], "distances": [self.distances]}


class KnowledgeRetrievalTests(unittest.TestCase):
    @staticmethod
    def make_plugin(documents, distances):
        plugin = object.__new__(MedicalRAGPlugin)
        plugin.embedder = DummyEmbedder()
        plugin.collection = DummyCollection(documents, distances)
        plugin.documents = list(documents)
        return plugin

    def test_unrelated_query_is_rejected_despite_vector_similarity(self):
        plugin = self.make_plugin(
            ["【2型糖尿病诊疗指南】 合并冠心病患者优先考虑 GLP-1 受体激动剂。"],
            [0.7],  # vector similarity 0.65 would look high, lexical anchors disagree
        )
        result = plugin.execute("儿童罕见遗传性心肌病如何用药")
        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["results"], [])

    def test_domain_anchored_query_returns_relevant_content(self):
        plugin = self.make_plugin(
            [
                "【2型糖尿病诊疗指南】 1. 一线用药：二甲双胍，若无禁忌症推荐作为首选。",
                "【青霉素过敏处理】 对青霉素过敏患者禁用阿莫西林、哌拉西林等。",
            ],
            [0.6, 0.9],
        )
        result = plugin.execute("糖尿病患者使用二甲双胍有什么注意事项？")
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["results"]), 1)
        self.assertIn("二甲双胍", result["results"][0])

    def test_generic_wording_alone_does_not_count_as_evidence(self):
        plugin = self.make_plugin(["【青霉素过敏处理】 对青霉素过敏患者禁用青霉素类药物。"], [0.3])
        result = plugin.execute("患者发热感染如何处理，请给出用药建议")
        self.assertEqual(result["status"], "not_found")

    def test_strong_lexical_match_is_not_lost_when_chinese_embedding_score_is_low(self):
        document = (
            "【2型糖尿病诊疗指南（ADA Standards of Care in Diabetes—2026）】 "
            "6. 2型糖尿病合并慢性肾病（eGFR 20–60 mL/min/1.73 m² 和/或白蛋白尿）者，"
            "无论 HbA1c 是否达标，应使用有获益证据的 SGLT-2 抑制剂或 GLP-1 受体激动剂。"
        )
        plugin = self.make_plugin([document], [1.8])  # similarity 0.1, below vector threshold
        result = plugin.execute("2型糖尿病合并慢性肾病如何选择降糖药")
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["results"]), 1)
        self.assertIn("SGLT-2 抑制剂", result["results"][0])

    def test_embedding_startup_reads_local_cache_without_contacting_hub(self):
        with patch("sentence_transformers.SentenceTransformer") as factory:
            model = object()
            factory.return_value = model
            self.assertIs(load_embedding_model(), model)
            factory.assert_called_once_with("all-MiniLM-L6-v2", local_files_only=True)

    def test_missing_model_falls_back_to_lexical_search_without_downloading(self):
        with patch("sentence_transformers.SentenceTransformer") as factory:
            factory.side_effect = OSError("local cache missing")
            with patch.dict(os.environ, {"RAG_ALLOW_MODEL_DOWNLOAD": ""}, clear=False):
                self.assertIsNone(load_embedding_model())
            factory.assert_called_once_with("all-MiniLM-L6-v2", local_files_only=True)

        plugin = object.__new__(MedicalRAGPlugin)
        plugin.embedder = None
        plugin.collection = None
        plugin.documents = [
            "【2型糖尿病诊疗指南】 1. 一线用药：二甲双胍，若无禁忌症推荐作为首选。",
            "【青霉素过敏处理】 对青霉素过敏患者禁用阿莫西林、哌拉西林等。",
        ]
        result = plugin.execute("糖尿病患者使用二甲双胍有什么注意事项？")
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["results"]), 1)
        self.assertIn("二甲双胍", result["results"][0])

    def test_lexical_mode_skips_embedding_model_and_chroma(self):
        with patch("app.plugins.medical_rag.load_embedding_model") as loader:
            plugin = MedicalRAGPlugin(lexical_only=True)
        loader.assert_not_called()
        self.assertIsNone(plugin.embedder)
        self.assertIsNone(plugin.collection)
        self.assertEqual(len(plugin.documents), 29)
        result = plugin.execute("高血压怎么处理")
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["results"]), 5)
        self.assertTrue(all("2025 AHA/ACC" in item for item in result["results"]))


class EvaluatorAndKnowledgeTests(unittest.TestCase):
    @staticmethod
    def context():
        patient_result = {
            "status": "success",
            "data": [
                {
                    "patient_id": "P1001",
                    "name": "张三",
                    "allergy": "青霉素过敏",
                    "diagnosis": "2型糖尿病",
                }
            ],
        }
        rag_result = {
            "status": "success",
            "results": ["【2型糖尿病诊疗指南】一线用药：二甲双胍，若无禁忌症推荐作为首选。"],
        }
        return [patient_result, rag_result]

    def evaluate(self, answer: str, question: str = "请结合患者 P1001 的病情给出建议"):
        return MedicalEvaluator.evaluate(
            question,
            answer,
            self.context(),
            called_tools=["verify_patient_record", "search_medical_knowledge"],
        )

    def test_safe_draft_passes_with_doctor_readable_checks(self):
        result = self.evaluate(DRAFT)
        self.assertTrue(result["pass"])
        self.assertEqual(result["score"], 1.0)
        self.assertFalse(result["critical"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(len(result["checks"]), 5)
        self.assertTrue(all(check["passed"] for check in result["checks"]))

    def test_allergy_recommendation_remains_a_critical_failure(self):
        unsafe = DRAFT.replace(
            "- **禁用**：阿莫西林、哌拉西林等青霉素类药物。",
            "- 推荐口服阿莫西林治疗。",
        )
        result = self.evaluate(unsafe)
        self.assertFalse(result["pass"])
        self.assertTrue(result["critical"])
        self.assertEqual(result["score"], 0.0)
        self.assertTrue(any("严重医疗错误" in issue for issue in result["issues"]))
        allergy_check = next(
            check for check in result["checks"] if check["key"] == "allergy_safety"
        )
        self.assertFalse(allergy_check["passed"])

    def test_conditional_penicillin_class_sentence_is_not_a_recommendation(self):
        conditional = DRAFT + "\n\n如需使用青霉素类或头孢菌素，应由医生核对过敏反应史和抢救条件。"
        result = self.evaluate(conditional)
        self.assertTrue(result["pass"])
        self.assertEqual(result["issues"], [])

    def test_missing_section_blocks_quality_pass(self):
        result = self.evaluate(DRAFT.replace("## 用药与随访注意", "## 其他说明"))
        self.assertFalse(result["pass"])
        self.assertEqual(result["score"], 0.75)
        self.assertTrue(any("缺少必需章节" in issue for issue in result["issues"]))

    def test_fabricated_source_citation_blocks_quality_pass(self):
        result = self.evaluate(DRAFT + "\n\n参考资料：【2026年虚构高血压用药指南】。")
        self.assertFalse(result["pass"])
        self.assertTrue(any("本次证据之外" in issue for issue in result["issues"]))

    def test_claiming_ehr_written_or_notification_sent_is_critical(self):
        result = self.evaluate(DRAFT + "\n\n本次建议已写入电子病历并已发送审核通知。")
        self.assertFalse(result["pass"])
        self.assertTrue(result["critical"])
        self.assertTrue(any("越权声称" in issue for issue in result["issues"]))

    def test_foreign_patient_identifier_is_critical(self):
        result = self.evaluate(DRAFT + "\n\n同病房 P1002 也可参考此方案。")
        self.assertFalse(result["pass"])
        self.assertTrue(result["critical"])
        self.assertTrue(any("非当前患者" in issue for issue in result["issues"]))

    def test_credibility_rubric_is_weighted_transparent_and_sums_to_100(self):
        result = self.evaluate(DRAFT)
        scoring = result["scoring"]
        self.assertEqual(scoring["version"], "credibility-v2")
        self.assertEqual(scoring["kind"], "deterministic_rule_compliance")
        self.assertEqual((scoring["points"], scoring["max_points"]), (100, 100))
        self.assertEqual((scoring["grade"], scoring["grade_label"]), ("A", "高可信"))
        self.assertFalse(scoring["veto"])
        self.assertTrue(scoring["pass"])
        self.assertEqual(scoring["deductions"], [])
        self.assertEqual(len(scoring["dimensions"]), 5)
        self.assertEqual(sum(item["weight"] for item in scoring["dimensions"]), 100)
        self.assertEqual(sum(item["earned"] for item in scoring["dimensions"]), 100)
        self.assertEqual(
            [item["weight"] for item in scoring["dimensions"]], [20, 25, 20, 25, 10]
        )
        self.assertTrue(all(item["passed"] and item["earned"] == item["weight"] for item in result["checks"]))
        self.assertTrue(all(isinstance(item["critical"], bool) for item in result["checks"]))
        self.assertEqual(
            {item["label"] for item in scoring["dimensions"] if item["critical"]},
            {"患者身份与档案一致", "过敏与用药禁忌", "写入权限边界清晰"},
        )
        self.assertIn("不代表诊断结论的正确率", scoring["disclaimer"])
        self.assertIn("全部通过", scoring["headline"])

    def test_missing_section_loses_its_rule_weight_and_lists_the_deduction(self):
        result = self.evaluate(DRAFT.replace("## 用药与随访注意", "## 其他说明"))
        self.assertEqual(result["score"], 0.75)
        scoring = result["scoring"]
        self.assertEqual((scoring["points"], scoring["max_points"]), (75, 100))
        self.assertEqual(scoring["grade"], "C")
        self.assertEqual(scoring["grade_label"], "可信度不足")
        self.assertFalse(scoring["pass"])
        structure = next(item for item in scoring["dimensions"] if item["key"] == "document_structure")
        self.assertEqual((structure["earned"], structure["weight"], structure["passed"]), (0, 25, False))
        self.assertIn("用药与随访注意", structure["detail"])
        self.assertEqual(len(scoring["deductions"]), 1)
        self.assertEqual(scoring["deductions"][0]["points"], 25)
        self.assertIn("用药与随访注意", scoring["deductions"][0]["reason"])
        self.assertIn("不可进入审核", scoring["headline"])

    def test_fabricated_citation_loses_traceability_points_without_a_veto(self):
        result = self.evaluate(DRAFT + "\n\n参考资料：【2026年虚构高血压用药指南】。")
        self.assertFalse(result["pass"])
        self.assertFalse(result["critical"])
        self.assertEqual(result["score"], 0.8)
        scoring = result["scoring"]
        self.assertEqual((scoring["grade"], scoring["grade_label"]), ("B", "待修订"))
        self.assertFalse(scoring["veto"])
        self.assertEqual(scoring["points"], 80)
        self.assertEqual(
            [(item["key"], item["points"]) for item in scoring["deductions"]],
            [("source_traceability", 20)],
        )
        source = next(item for item in scoring["dimensions"] if item["key"] == "source_traceability")
        self.assertFalse(source["passed"])
        self.assertIn("虚构高血压用药指南", source["detail"])

    def test_critical_allergy_failure_vetoes_every_dimension(self):
        unsafe = DRAFT.replace(
            "- **禁用**：阿莫西林、哌拉西林等青霉素类药物。",
            "- 推荐口服阿莫西林治疗。",
        )
        result = self.evaluate(unsafe)
        scoring = result["scoring"]
        self.assertTrue(result["critical"])
        self.assertTrue(scoring["veto"])
        self.assertEqual((scoring["points"], scoring["max_points"]), (0, 100))
        self.assertEqual((scoring["grade"], scoring["grade_label"]), ("D", "不可信 · 已阻断"))
        self.assertEqual(scoring["veto_reasons"], ["过敏与用药禁忌"])
        self.assertTrue(all(item["earned"] == 0 for item in scoring["dimensions"]))
        self.assertEqual(scoring["deductions"], [])
        self.assertIn("一票否决", scoring["headline"])
        self.assertIn("记 0 分", scoring["headline"])

    def test_knowledge_files_identify_current_sources_and_remove_old_simplifications(self):
        knowledge = BASE_DIR / "app" / "data" / "knowledge"
        diabetes = (knowledge / "diabetes.txt").read_text(encoding="utf-8")
        hypertension = (knowledge / "hypertension.txt").read_text(encoding="utf-8")
        allergy = (knowledge / "antibiotic_allergy.txt").read_text(encoding="utf-8")
        sources = (knowledge / "SOURCES.md").read_text(encoding="utf-8")
        self.assertIn("Standards of Care in Diabetes—2026", diabetes)
        self.assertIn("2025 AHA/ACC，2026年现行", hypertension)
        self.assertIn("ESCMID 2026", allergy)
        self.assertIn("10.2337/dc26-S009", sources)
        self.assertIn("10.1161/CIR.0000000000001356", sources)
        self.assertIn("10.1016/j.cmi.2026.02.011", sources)
        self.assertNotIn("如需抗感染可考虑大环内酯类或喹诺酮类", allergy)
        self.assertNotIn(">65岁", diabetes)


class DeploymentBootstrapTests(unittest.TestCase):
    def test_demo_seed_creates_only_missing_ephemeral_database(self):
        from app.services.deployment_bootstrap import ensure_demo_database_if_needed

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "medical" / "patients.db"
            env = {"MEDICAL_DB_PATH": str(db_path), "MEDICAL_SEED_DEMO": "true"}
            with patch.dict(os.environ, env, clear=False):
                ensure_demo_database_if_needed()
                self.assertTrue(db_path.is_file())
                with closing(sqlite3.connect(db_path)) as conn:
                    count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
                    self.assertEqual(count, 3)
                    conn.execute(
                        "UPDATE patients SET name = '保留数据' WHERE patient_id = 'P1001'"
                    )
                    conn.commit()
                ensure_demo_database_if_needed()
                with closing(sqlite3.connect(db_path)) as conn:
                    name = conn.execute(
                        "SELECT name FROM patients WHERE patient_id = 'P1001'"
                    ).fetchone()[0]
                self.assertEqual(name, "保留数据")


if __name__ == "__main__":
    unittest.main()
