import json
import logging
import re
import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from app.core.llm_adapter import LLMAdapter, LLMConfigurationError
from app.harness.evaluator import REQUIRED_SECTIONS, MedicalEvaluator
from app.plugins.medical_rag import MedicalRAGPlugin, informative_terms
from app.plugins.patient_db import PatientDBPlugin
from app.services.evidence_gate import (
    blocked_evaluation,
    boundary_from_evidence,
    build_boundary_answer,
    assess_evidence,
)
from app.services.medical_repository import get_patient
from app.services.workflow_repository import (
    create_review_task,
    ensure_workflow_schema,
    get_thread_history,
)


logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是资深临床医疗辅助助手。必须先调用工具获取患者基础信息和医学知识库依据，再严谨回答。

证据与安全约束（必须全部遵守）：
1. 只能使用工具实际返回的患者档案和医学知识库原文，不得使用模型记忆、推测或库外指南补充临床结论。
2. 不得编造检查结果、诊断、药物、剂量、指南名称或参考文献；工具没有返回的内容一律视为“未提供”。
3. “指南依据”只能概括本次工具返回的知识库条文，并保留来源标题；不得将库外内容写成指南依据。
4. 如某项信息不足，明确写“现有依据未提供”，不得据此输出具体诊断、检查或用药建议。
5. 你的输出只是待医生审核的草案，不能直接写库，也不能声称已经写入病历。
6. 正文面向医生，必须使用自然语言，不得出现英文工具函数名、内部字段名或调用名（例如 verify_patient_record、search_medical_knowledge）；需要提及时分别写“核验患者档案”“检索医学指南”。

回答必须严格包含以下四个部分（用 Markdown 二级标题）：
## 患者信息
## 指南依据
## 临床诊断建议
## 用药与随访注意

其中【临床诊断建议】应尽量按工具已返回的依据，给出：
1. 初步诊断 / 病情评估
2. 并发症或高危风险提示
3. 建议补充的检查项目
4. 治疗原则与随访建议
如果知识库条文未覆盖其中某项，必须明确标记“现有依据未提供”，不得自行补全。
涉及青霉素过敏等禁忌必须明确写“禁用”。"""

VERIFY_PATIENT_TOOL = "verify_patient_record"
TOOL_LABELS = {
    VERIFY_PATIENT_TOOL: "核验患者档案",
    "query_patient_info": "核验患者档案",
    "search_medical_knowledge": "检索医学指南",
}
LEGACY_TOOL_ALIASES = {"query_patient_info": VERIFY_PATIENT_TOOL}

WORKFLOW_STEPS = (
    ("intake", "接收医生输入"),
    ("verify_patient", "核验患者档案"),
    ("retrieve_evidence", "检索知识库证据"),
    ("boundary_gate", "证据与安全边界检查"),
    ("generation", "生成诊断建议草案"),
    ("evaluation", "质量与安全评估"),
    ("human_review", "等待医生审核"),
    ("ehr_write", "写入电子病历"),
    ("notify", "发送审核通知"),
)

THREAD_HISTORY_LIMIT = 6
FOLLOWUP_GENERIC_TERMS = frozenset(
    {
        "其他",
        "他的",
        "的方",
        "疗方",
        "的治",
        "好的",
        "办法",
        "法吗",
        "的办",
        "有别",
        "还有",
        "别的",
        "个方",
        "案呢",
        "一种",
        "以吗",
        "换一",
        "种药",
        "药可",
        "么办",
        "怎么",
        "么治",
        "么处",
        "压怎",
    }
)


class ConsultationError(RuntimeError):
    """A user-safe error raised by the consultation workflow."""


class WorkflowTracker:
    """Small state machine used to make orchestration progress explicit."""

    def __init__(self) -> None:
        self._steps = [
            {"key": key, "label": label, "status": "pending"}
            for key, label in WORKFLOW_STEPS
        ]

    def set(self, key: str, status: str) -> "WorkflowTracker":
        for step in self._steps:
            if step["key"] == key:
                step["status"] = status
                break
        return self

    def snapshot(self) -> list[dict[str, str]]:
        return [dict(step) for step in self._steps]


@lru_cache(maxsize=1)
def get_llm() -> LLMAdapter:
    return LLMAdapter()


@lru_cache(maxsize=1)
def get_plugins() -> dict[str, PatientDBPlugin | MedicalRAGPlugin]:
    return {
        VERIFY_PATIENT_TOOL: PatientDBPlugin(),
        "search_medical_knowledge": MedicalRAGPlugin(),
    }


def _read(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _iter_stream(
    stream: Any,
    tool_calls: dict[int, dict[str, str]],
    content_parts: list[str],
) -> Iterator[str]:
    """Yield content deltas while collecting fragmented tool calls."""
    try:
        for chunk in stream:
            choices = _read(chunk, "choices") or []
            if not choices:
                continue
            delta = _read(choices[0], "delta")
            if delta is None:
                continue

            content = _read(delta, "content")
            if content:
                content_parts.append(content)
                yield content

            for call_delta in _read(delta, "tool_calls") or []:
                index = _read(call_delta, "index")
                if index is None:
                    index = len(tool_calls)
                entry = tool_calls.setdefault(
                    index, {"id": "", "name": "", "arguments": ""}
                )
                call_id = _read(call_delta, "id")
                if call_id:
                    entry["id"] = call_id
                function = _read(call_delta, "function")
                if function is not None:
                    name_piece = _read(function, "name")
                    if name_piece:
                        entry["name"] += name_piece
                    argument_piece = _read(function, "arguments")
                    if argument_piece:
                        entry["arguments"] += argument_piece
    finally:
        close = getattr(stream, "close", None)
        if callable(close):
            close()


def _status(stage: str, message: str) -> dict[str, Any]:
    return {"type": "status", "stage": stage, "message": message}


def _workflow(tracker: WorkflowTracker) -> dict[str, Any]:
    return {"type": "workflow", "steps": tracker.snapshot()}


def _activity(step: str, title: str, detail: str = "", status: str = "info") -> dict[str, Any]:
    """One human-readable entry for a workflow step's execution detail panel."""
    return {
        "type": "step_activity",
        "step": step,
        "title": title,
        "detail": detail,
        "status": status,
    }


def _clip(text: Any, limit: int = 420) -> str:
    compact = " ".join(str(text or "").split())
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


def _result_tone(status: Any) -> str:
    if status == "success":
        return "done"
    if status == "not_found":
        return "blocked"
    if status == "error":
        return "warning"
    return "info"


def _source_titles_from_results(results: Any) -> list[str]:
    titles: list[str] = []
    if not isinstance(results, list):
        return titles
    for document in results:
        match = re.search(r"【([^】]+)】", str(document))
        title = match.group(1).strip() if match else ""
        if title and title not in titles:
            titles.append(title)
    return titles


def _tool_summary(name: str, result: Any) -> str:
    if not isinstance(result, dict):
        return "工具已返回结果"
    status = result.get("status")
    if name in {VERIFY_PATIENT_TOOL, "query_patient_info"}:
        if status == "success":
            count = len(result.get("data") or [])
            return f"已找到 {count} 份患者档案"
        if status == "not_found":
            return "未找到匹配的患者档案"
    if name == "search_medical_knowledge":
        if status == "success":
            count = len(result.get("results") or [])
            return f"已命中 {count} 条相关知识库依据"
        if status == "not_found":
            return "未命中相关知识库依据"
    if status == "error":
        return "检索暂不可用"
    return "检索已完成"


def _build_tool_call_message(
    content: str, tool_calls: dict[int, dict[str, str]]
) -> dict[str, Any]:
    calls = []
    for index, call in sorted(tool_calls.items()):
        calls.append(
            {
                "id": call["id"] or f"call_{index}",
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": call["arguments"] or "{}",
                },
            }
        )
    return {"role": "assistant", "content": content or None, "tool_calls": calls}


def _tool_call_id(index: int, call: dict[str, str]) -> str:
    return call["id"] or f"call_{index}"


def _execute_tools(
    tool_calls: dict[int, dict[str, str]],
    plugins: dict[str, Any],
    messages: list[dict[str, Any]],
    observations: list[tuple[str, Any]],
) -> Iterator[dict[str, Any]]:
    for index, call in sorted(tool_calls.items()):
        name = LEGACY_TOOL_ALIASES.get(call["name"], call["name"])
        label = TOOL_LABELS.get(name, name or "调用临床工具")
        try:
            arguments = json.loads(call["arguments"] or "{}")
        except json.JSONDecodeError:
            logger.warning("Model returned invalid tool arguments for %s", name)
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {"query": str(arguments)}

        yield {"type": "tool_start", "name": name, "label": label}
        plugin = plugins.get(name)
        if plugin is None:
            result: Any = {"status": "error", "message": "tool not found"}
        else:
            try:
                result = plugin.execute(**arguments)
            except Exception:
                logger.exception("Clinical tool failed: %s", name)
                result = {"status": "error", "message": "tool execution failed"}

        messages.append(
            {
                "role": "tool",
                "tool_call_id": _tool_call_id(index, call),
                "content": json.dumps(result, ensure_ascii=False),
            }
        )
        observations.append((name, result))
        status_value = (
            result.get("status", "success") if isinstance(result, dict) else "success"
        )
        summary = _tool_summary(name, result)
        yield {
            "type": "tool_end",
            "name": name,
            "label": label,
            "status": status_value,
            "summary": summary,
        }
        tone = _result_tone(status_value)
        if name == "search_medical_knowledge":
            query = _clip(arguments.get("query") or "", 240)
            results = result.get("results") if isinstance(result, dict) else []
            titles = _source_titles_from_results(results)
            pieces: list[str] = []
            if query:
                pieces.append(f"检索词：「{query}」")
            pieces.append(summary)
            if titles:
                pieces.append("命中来源：" + "、".join(f"《{title}》" for title in titles))
            yield _activity(
                "retrieve_evidence", "检索医学指南", "；".join(pieces), tone
            )
        elif name == VERIFY_PATIENT_TOOL:
            yield _activity(
                "verify_patient",
                "模型调用患者档案核验",
                f"调用参数：{_clip(json.dumps(arguments, ensure_ascii=False), 200)}；结果：{summary}",
                tone,
            )


def _split_boundary_text(text: str, size: int = 56) -> Iterator[str]:
    for start in range(0, len(text), size):
        yield text[start : start + size]


VISIBLE_TOOL_NAMES = {
    "verify_patient_record": "核验患者档案",
    "query_patient_info": "核验患者档案",
    "search_medical_knowledge": "检索医学指南",
}


class _VisibleToolNameSanitizer:
    """Replace raw tool identifiers with clinician-facing names, even if split across chunks."""

    def __init__(self) -> None:
        self.pending = ""

    def feed(self, chunk: str) -> str:
        self.pending += chunk
        visible: list[str] = []
        while self.pending:
            lower = self.pending.lower()
            found_pos: int | None = None
            found_name = ""
            for raw_name in VISIBLE_TOOL_NAMES:
                position = lower.find(raw_name.lower())
                if position != -1 and (
                    found_pos is None
                    or position < found_pos
                    or (position == found_pos and len(raw_name) > len(found_name))
                ):
                    found_pos = position
                    found_name = raw_name
            if found_pos is not None:
                if found_pos:
                    visible.append(self.pending[:found_pos])
                visible.append(VISIBLE_TOOL_NAMES[found_name])
                self.pending = self.pending[found_pos + len(found_name) :]
                continue

            hold = 0
            for raw_name in VISIBLE_TOOL_NAMES:
                raw_lower = raw_name.lower()
                for length in range(min(len(raw_lower) - 1, len(lower)), 0, -1):
                    if lower.endswith(raw_lower[:length]):
                        hold = max(hold, length)
                        break
            if hold:
                visible.append(self.pending[:-hold])
                self.pending = self.pending[-hold:]
            else:
                visible.append(self.pending)
                self.pending = ""
            break
        return "".join(visible)

    def flush(self) -> str:
        tail = self.pending
        self.pending = ""
        return tail


def _persist_review_task(
    *,
    doctor_id: str | None,
    question: str,
    answer: str,
    evaluation: dict[str, Any],
    evidence: dict[str, Any],
    can_write_ehr: bool,
    task_status: str,
    thread_id: str,
) -> str:
    task_id = uuid.uuid4().hex
    create_review_task(
        {
            "id": task_id,
            "thread_id": thread_id,
            "doctor_id": doctor_id,
            "patient_id": evidence.get("patient_id"),
            "question": question,
            "answer": answer,
            "status": task_status,
            "can_write_ehr": can_write_ehr,
            "evaluation": evaluation,
            "evidence": evidence,
        }
    )
    return task_id


def _resolve_thread_context(
    thread_id: str | None,
    doctor_id: str | None,
    patient_id: str | None,
) -> tuple[str, list[dict[str, Any]]]:
    """Keep memory only for the same doctor + patient conversation."""
    if not thread_id:
        return uuid.uuid4().hex, []
    history = get_thread_history(thread_id, limit=THREAD_HISTORY_LIMIT)
    if not history:
        return uuid.uuid4().hex, []
    latest = history[-1]
    if (latest.get("doctor_id") or None) != (doctor_id or None):
        return uuid.uuid4().hex, []
    if (latest.get("patient_id") or None) != (patient_id or None):
        return uuid.uuid4().hex, []
    return thread_id, history


def _context_anchor_terms(text: str) -> set[str]:
    return informative_terms(text) - FOLLOWUP_GENERIC_TERMS


def _is_context_dependent_followup(
    question: str, history: list[dict[str, Any]]
) -> bool:
    cleaned = question.strip()
    if not cleaned or not history:
        return False
    current_terms = _context_anchor_terms(cleaned)
    if not current_terms:
        return True
    context_terms: set[str] = set()
    for turn in history[-2:]:
        context_terms |= _context_anchor_terms(str(turn.get("question") or ""))
    # A new topic such as “高血压怎么处理” carries anchors absent from passed
    # history and must be blocked if the knowledge base has no evidence for it.
    return bool(current_terms & context_terms)


def _append_context_rag_exchange(
    messages: list[dict[str, Any]],
    query: str,
    result: Any,
) -> None:
    call_id = "call_context_rag"
    messages.append(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": "search_medical_knowledge",
                        "arguments": json.dumps({"query": query}, ensure_ascii=False),
                    },
                }
            ],
        }
    )
    messages.append(
        {
            "role": "tool",
            "tool_call_id": call_id,
            "content": json.dumps(result, ensure_ascii=False),
        }
    )


def stream_consultation(
    question: str,
    doctor_id: str | None = None,
    patient_id: str | None = None,
    thread_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Run the evidence-gated, tool-assisted workflow and yield SSE-ready events."""
    tracker = WorkflowTracker()
    messages: list[dict[str, Any]] = []
    try:
        ensure_workflow_schema()
        yield _workflow(tracker)
        thread_id, history = _resolve_thread_context(thread_id, doctor_id, patient_id)
        yield {
            "type": "thread",
            "thread_id": thread_id,
            "turn_count": len(history),
            "history": [{"question": turn["question"]} for turn in history],
        }
        tracker.set("intake", "done")
        tracker.set("verify_patient", "active")
        yield _workflow(tracker)
        yield _activity(
            "intake",
            "收到医生问诊问题",
            f"共 {len(question)} 个字符；"
            + (
                f"同一医患会话，承接 {len(history)} 轮已通过对话"
                if history
                else "新建会话，未承接历史对话"
            ),
            "done",
        )

        bound_patient = get_patient(patient_id) if patient_id else None
        # The verification step is orchestration-owned: it must be visible even
        # when the model forgets to call the patient tool or no patient was chosen.
        if bound_patient is not None:
            patient_label = (
                f"{bound_patient.get('department') or '未填写科室'}-"
                f"{bound_patient.get('name') or bound_patient['patient_id']}"
                f"（{bound_patient.get('inpatient_no') or bound_patient['patient_id']}）"
            )
            verification_summary = f"已核验患者：{patient_label}"
            verification_result: dict[str, Any] = {
                "status": "success",
                "data": [bound_patient],
                "message": "系统已按所选患者档案完成核验",
            }
        else:
            verification_summary = "未选择患者档案，未完成身份核验"
            verification_result = {
                "status": "not_found",
                "data": [],
                "message": verification_summary,
            }
        yield {
            "type": "tool_start",
            "name": VERIFY_PATIENT_TOOL,
            "label": TOOL_LABELS[VERIFY_PATIENT_TOOL],
        }
        yield {
            "type": "tool_end",
            "name": VERIFY_PATIENT_TOOL,
            "label": TOOL_LABELS[VERIFY_PATIENT_TOOL],
            "status": verification_result["status"],
            "summary": verification_summary,
        }
        if bound_patient is not None:
            yield _activity(
                "verify_patient",
                "读取已选患者档案",
                f"已绑定患者 {bound_patient.get('patient_id')}（来自当前选择），"
                "系统以该档案作为本次任务的唯一患者对象",
                "done",
            )
            yield _activity(
                "verify_patient",
                "档案核验通过",
                f"{verification_summary}；过敏史：{bound_patient.get('allergy') or '未记录'}；"
                f"当前用药：{bound_patient.get('medication') or '未记录'}",
                "done",
            )
        else:
            yield _activity(
                "verify_patient",
                "未选择患者档案",
                f"{verification_summary}；无法将建议绑定到具体患者，门禁将阻断个体化建议",
                "blocked",
            )
        observations: list[tuple[str, Any]] = [
            (VERIFY_PATIENT_TOOL, verification_result)
        ]

        system_prompt = SYSTEM_PROMPT
        if bound_patient is not None:
            system_prompt += (
                f"\n\n系统已绑定并预核验患者档案：{bound_patient['patient_id']}。"
                f"请以此患者为唯一对象，并仍须调用 {VERIFY_PATIENT_TOOL} 与 "
                "search_medical_knowledge 获取本次证据。"
            )
        messages = [
            {"role": "system", "content": system_prompt},
        ]
        for turn in history:
            messages.append({"role": "user", "content": turn["question"]})
            messages.append({"role": "assistant", "content": turn["answer"]})
        messages.append({"role": "user", "content": question})

        yield _status("preparing", "正在准备任务编排与临床知识库…")
        llm = get_llm()
        plugins = get_plugins()
        tools = [plugin.to_tool_schema() for plugin in plugins.values()]

        yield _status("thinking", "正在分析医生输入并规划检索步骤…")
        first_tool_calls: dict[int, dict[str, str]] = {}
        first_content: list[str] = []
        first_stream = llm.chat_stream(messages, tools=tools)
        # The first pass may contain an ungrounded preamble. It is intentionally
        # not shown; only the evidence-gated final draft is streamed to doctors.
        for _ in _iter_stream(first_stream, first_tool_calls, first_content):
            pass
        yield {"type": "reset"}

        if first_tool_calls:
            messages.append(_build_tool_call_message("".join(first_content), first_tool_calls))
            for event in _execute_tools(first_tool_calls, plugins, messages, observations):
                yield event

        # Short follow-ups such as “其他的方案” lose their domain anchors without
        # the previous turn. Retry retrieval with the recent thread context, then
        # run the same evidence gate on the enriched result.
        if history and _is_context_dependent_followup(question, history):
            knowledge_results = [
                result
                for name, result in observations
                if name == "search_medical_knowledge" and isinstance(result, dict)
            ]
            has_knowledge = any(
                result.get("status") == "success" and result.get("results")
                for result in knowledge_results
            )
            if not has_knowledge:
                contextual_query = "\n".join(
                    [turn["question"] for turn in history[-2:]] + [question.strip()]
                )
                label = TOOL_LABELS["search_medical_knowledge"]
                yield {
                    "type": "tool_start",
                    "name": "search_medical_knowledge",
                    "label": label,
                }
                rag_plugin = plugins.get("search_medical_knowledge")
                if rag_plugin is None:
                    result: Any = {"status": "error", "results": []}
                else:
                    try:
                        result = rag_plugin.execute(query=contextual_query)
                    except Exception:
                        logger.exception("Contextual knowledge retrieval failed")
                        result = {"status": "error", "results": []}
                _append_context_rag_exchange(messages, contextual_query, result)
                observations.append(("search_medical_knowledge", result))
                contextual_status = (
                    result.get("status", "success") if isinstance(result, dict) else "success"
                )
                contextual_summary = _tool_summary("search_medical_knowledge", result)
                yield {
                    "type": "tool_end",
                    "name": "search_medical_knowledge",
                    "label": label,
                    "status": contextual_status,
                    "summary": contextual_summary,
                }
                contextual_titles = _source_titles_from_results(
                    result.get("results") if isinstance(result, dict) else []
                )
                yield _activity(
                    "retrieve_evidence",
                    "结合上文补全检索",
                    "追问缺少独立检索词，已将最近已通过对话与本次追问合并后重新检索："
                    f"「{_clip(contextual_query, 260)}」；{contextual_summary}"
                    + (
                        "；命中来源：" + "、".join(f"《{title}》" for title in contextual_titles)
                        if contextual_titles
                        else ""
                    ),
                    _result_tone(contextual_status),
                )

        evidence = assess_evidence(observations, bound_patient)
        tracker.set("verify_patient", "done" if evidence.patient_verified else "blocked")
        tracker.set("retrieve_evidence", "done" if evidence.knowledge_hits > 0 else "blocked")
        yield _workflow(tracker)
        if evidence.knowledge_hits > 0:
            source_text = "、".join(f"《{title}》" for title in evidence.sources)
            yield _activity(
                "retrieve_evidence",
                "汇总本次可引用依据",
                f"共命中 {evidence.knowledge_hits} 条可引用依据"
                + (f"，来源：{source_text}" if source_text else ""),
                "done",
            )
        else:
            yield _activity(
                "retrieve_evidence",
                "证据汇总",
                "本次任务没有检索到可引用的知识库依据，进入证据门禁判定",
                "blocked",
            )

        tracker.set("boundary_gate", "active")
        yield _workflow(tracker)
        if not evidence.sufficient:
            tracker.set("boundary_gate", "blocked")
            for downstream in ("generation", "evaluation", "human_review", "ehr_write", "notify"):
                tracker.set(downstream, "skipped")
            yield _workflow(tracker)
            yield _activity(
                "boundary_gate",
                "证据与安全边界检查未通过",
                "；".join(evidence.issues) + "。已阻止生成具体临床建议，后续步骤不再执行",
                "blocked",
            )
            answer = build_boundary_answer(evidence)
            boundary = boundary_from_evidence(evidence)
            evaluation = blocked_evaluation(evidence)
            yield _status("boundary", "证据核验未通过，已按安全边界停止生成具体临床建议。")
            for part in _split_boundary_text(answer):
                yield {"type": "delta", "content": part}
            yield {
                "type": "evaluation",
                "evaluation": evaluation,
                "need_human_confirm": False,
            }
            task_id = _persist_review_task(
                doctor_id=doctor_id,
                question=question,
                answer=answer,
                evaluation=evaluation,
                evidence=evidence.to_dict(),
                can_write_ehr=False,
                task_status="blocked_by_evidence",
                thread_id=thread_id,
            )
            yield {
                "type": "done",
                "task_id": task_id,
                "evaluation": evaluation,
                "need_human_confirm": False,
                "can_write_ehr": False,
                "evidence": evidence.to_dict(),
                "boundary": boundary,
                "diagnosis_advice": [],
                "thread_id": thread_id,
                "context_turns": len(history),
            }
            return

        tracker.set("boundary_gate", "done")
        yield _activity(
            "boundary_gate",
            "证据与安全边界检查通过",
            f"患者身份已核验；知识库命中 {evidence.knowledge_hits} 条可引用依据"
            + ("，来源：" + "、".join(f"《{title}》" for title in evidence.sources) if evidence.sources else "")
            + "；允许进入受约束生成",
            "done",
        )
        tracker.set("generation", "active")
        yield _workflow(tracker)
        yield _activity(
            "generation",
            "开始受约束生成",
            "证据门禁已通过；仅使用本次工具返回的患者档案与知识库原文，按四段式结构生成待审核草案",
            "active",
        )
        yield _status("generating", "证据核验通过，正在生成受约束的诊断建议草案…")

        final_tool_calls: dict[int, dict[str, str]] = {}
        final_content: list[str] = []
        visible_parts: list[str] = []
        sanitizer = _VisibleToolNameSanitizer()
        final_stream = llm.chat_stream(messages)
        for content in _iter_stream(final_stream, final_tool_calls, final_content):
            visible = sanitizer.feed(content)
            if visible:
                visible_parts.append(visible)
                yield {"type": "delta", "content": visible}
        tail = sanitizer.flush()
        if tail:
            visible_parts.append(tail)
            yield {"type": "delta", "content": tail}

        answer = "".join(visible_parts).strip()
        if not answer:
            raise ConsultationError("模型未返回有效内容，请重试")

        tracker.set("generation", "done")
        tracker.set("evaluation", "active")
        yield _workflow(tracker)
        present_sections = [name for name in REQUIRED_SECTIONS if name in answer]
        yield _activity(
            "generation",
            "草案生成完成",
            f"已输出 {len(answer)} 个字符；识别到章节：{'、'.join(present_sections) or '未识别到标准章节'}；草案尚未写入病历",
            "done",
        )
        yield _status("evaluating", "正在进行质量与安全评估…")
        yield _activity(
            "evaluation",
            "开始逐项规则校验",
            "患者身份与档案一致 · 四段式病历结构完整 · 指南依据可追溯 · 过敏与用药禁忌 · 写入权限边界；"
            "每项按权重计分，关键安全项未通过一票否决",
            "active",
        )
        tool_results = [result for _, result in observations]
        evaluation = MedicalEvaluator.evaluate(
            question,
            answer,
            tool_results,
            called_tools=[name for name, _ in observations],
            evidence=evidence,
        )
        evaluation["evidence_sufficient"] = True
        evaluation["blocked"] = False
        can_write_ehr = bool(evaluation.get("pass"))
        evaluation["can_write_ehr"] = can_write_ehr
        scoring = evaluation.get("scoring") or {}
        checks = evaluation.get("checks") or []
        passed_count = sum(1 for check in checks if check.get("passed"))
        points = scoring.get("points", int(round(float(evaluation.get("score", 0)) * 100)))
        max_points = scoring.get("max_points", 100)
        grade = scoring.get("grade", "—")
        grade_label = scoring.get("grade_label", "")

        if can_write_ehr:
            tracker.set("evaluation", "done")
            tracker.set("human_review", "waiting")
            boundary = None
            need_human_confirm = True
            task_status = "awaiting_review"
            yield _activity(
                "evaluation",
                f"可信度评分 {points} / {max_points} 分 · {grade} 级 {grade_label}".strip(),
                f"{passed_count} / {len(checks)} 项规则通过；{scoring.get('headline', '')}",
                "done",
            )
            yield _activity(
                "human_review",
                "等待医生审核确认",
                "临床建议草案已生成但尚未写入病历；需由当前医生核对患者身份、证据与建议内容后最终确认",
                "active",
            )
        else:
            tracker.set("evaluation", "blocked")
            for downstream in ("human_review", "ehr_write", "notify"):
                tracker.set(downstream, "skipped")
            boundary = {
                "code": "evaluation_failed",
                "title": "质量与安全评估未通过",
                "message": "草案未通过质量与安全评估，已阻止进入病历审核。请修订后重新生成，或按院内规范线下处理。",
                "can_write_ehr": False,
            }
            need_human_confirm = False
            task_status = "blocked_by_evaluation"
            yield _activity(
                "evaluation",
                "质量与安全评估未通过",
                f"未通过 {len(checks) - passed_count} / {len(checks)} 项规则；"
                + "；".join(evaluation.get("issues") or [])
                + "。已阻止进入人工审核与病历写入",
                "blocked",
            )
            yield _activity(
                "evaluation",
                f"可信度评分 {points} / {max_points} 分 · {grade} 级 {grade_label}".strip(),
                scoring.get("headline", ""),
                "blocked",
            )
        yield _workflow(tracker)
        yield {
            "type": "evaluation",
            "evaluation": evaluation,
            "need_human_confirm": need_human_confirm,
        }
        task_id = _persist_review_task(
            doctor_id=doctor_id,
            question=question,
            answer=answer,
            evaluation=evaluation,
            evidence=evidence.to_dict(),
            can_write_ehr=can_write_ehr,
            task_status=task_status,
            thread_id=thread_id,
        )
        yield {
            "type": "done",
            "task_id": task_id,
            "evaluation": evaluation,
            "need_human_confirm": need_human_confirm,
            "can_write_ehr": can_write_ehr,
            "evidence": evidence.to_dict(),
            "boundary": boundary,
            "diagnosis_advice": [],
            "thread_id": thread_id,
            "context_turns": len(history),
        }
    except GeneratorExit:
        raise
    except LLMConfigurationError:
        logger.exception("Model provider is not configured")
        yield {
            "type": "error",
            "code": "llm_not_configured",
            "message": "智能助手尚未完成模型配置，请联系管理员。",
        }
    except ConsultationError as exc:
        logger.warning("Consultation failed: %s", exc)
        yield {"type": "error", "code": "consultation_failed", "message": str(exc)}
    except Exception:
        logger.exception("Consultation failed unexpectedly")
        yield {
            "type": "error",
            "code": "consultation_failed",
            "message": "智能助手暂时无法响应，请稍后重试。",
        }


def collect_consultation(
    question: str,
    doctor_id: str | None = None,
    patient_id: str | None = None,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Consume the streaming workflow for the non-streaming compatibility API."""
    answer_parts: list[str] = []
    done_event: dict[str, Any] | None = None
    for event in stream_consultation(
        question,
        doctor_id=doctor_id,
        patient_id=patient_id,
        thread_id=thread_id,
    ):
        event_type = event["type"]
        if event_type == "delta":
            answer_parts.append(event["content"])
        elif event_type == "reset":
            answer_parts.clear()
        elif event_type == "done":
            done_event = event
        elif event_type == "error":
            raise ConsultationError(event["message"])

    if done_event is None:
        raise ConsultationError("生成过程提前结束，请重试")
    return {
        "answer": "".join(answer_parts).strip(),
        "evaluation": done_event.get("evaluation"),
        "need_human_confirm": done_event.get("need_human_confirm", False),
        "diagnosis_advice": done_event.get("diagnosis_advice", []),
        "task_id": done_event.get("task_id"),
        "can_write_ehr": done_event.get("can_write_ehr", False),
        "evidence": done_event.get("evidence"),
        "boundary": done_event.get("boundary"),
        "thread_id": done_event.get("thread_id"),
        "context_turns": done_event.get("context_turns", 0),
    }
