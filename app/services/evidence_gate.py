import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.harness.evaluator import (
    CREDIBILITY_DISCLAIMER,
    CREDIBILITY_PASS_THRESHOLD,
    CREDIBILITY_SCALE,
    SCORING_VERSION,
)


@dataclass
class EvidenceAssessment:
    sufficient: bool
    patient_verified: bool
    patient_id: str | None
    patient: dict[str, Any] | None
    knowledge_hits: int
    sources: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # The frontend only needs stable patient fields for display in the
        # review summary; never expose raw tool payloads or retrieval chunks.
        if self.patient is not None:
            keep = (
                "patient_id",
                "inpatient_no",
                "name",
                "age",
                "gender",
                "department",
                "bed_no",
                "allergy",
                "diagnosis",
                "medication",
                "chief_complaint",
            )
            data["patient"] = {key: self.patient.get(key) for key in keep}
        return data


def _source_titles(documents: list[str]) -> list[str]:
    titles: list[str] = []
    for document in documents:
        matches = re.findall(r"【([^】]+)】", document)
        title = matches[0].strip() if matches else "知识库条文"
        if title and title not in titles:
            titles.append(title)
    return titles


def _unique_patients(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    patients: dict[str, dict[str, Any]] = {}
    for result in results:
        rows = result.get("data") if isinstance(result, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and row.get("patient_id"):
                patients.setdefault(str(row["patient_id"]).upper(), row)
    return list(patients.values())


def assess_evidence(
    observations: list[tuple[str, Any]],
    bound_patient: dict[str, Any] | None = None,
) -> EvidenceAssessment:
    """Apply the evidence gate to the exact tool observations of this task."""
    patient_rows: list[dict[str, Any]] = []
    knowledge_docs: list[str] = []
    patient_tool_called = False
    knowledge_tool_called = False
    knowledge_tool_error = False

    for name, result in observations:
        if not isinstance(result, dict):
            continue
        status = result.get("status")
        if name in {"verify_patient_record", "query_patient_info"}:
            patient_tool_called = True
            if status == "success":
                rows = result.get("data")
                if isinstance(rows, list):
                    patient_rows.extend(row for row in rows if isinstance(row, dict))
        elif name == "search_medical_knowledge":
            knowledge_tool_called = True
            if status == "success":
                documents = result.get("results")
                if isinstance(documents, list):
                    knowledge_docs.extend(
                        str(document) for document in documents if str(document).strip()
                    )
            elif status == "error":
                knowledge_tool_error = True

    issues: list[str] = []
    patient: dict[str, Any] | None = None
    if bound_patient is not None:
        patient = bound_patient
    else:
        unique_patients = _unique_patients([{"data": patient_rows}])
        if len(unique_patients) == 1:
            patient = unique_patients[0]
        elif len(unique_patients) > 1:
            issues.append("匹配到多位患者，无法唯一核验身份；请先选择具体患者档案")
        elif not patient_tool_called:
            issues.append("未完成患者档案核验，无法生成个体化临床建议")
        else:
            issues.append("未检索到与问题匹配的已核验患者档案")

    if not knowledge_docs:
        if not knowledge_tool_called:
            issues.append("未检索到知识库依据：本次任务没有完成医学知识检索")
        elif knowledge_tool_error:
            issues.append("知识库检索暂不可用，未取得可引用的医学依据")
        else:
            issues.append("知识库未命中与本问题直接相关的指南或规范依据")

    return EvidenceAssessment(
        sufficient=not issues,
        patient_verified=patient is not None,
        patient_id=str(patient["patient_id"]) if patient else None,
        patient=patient,
        knowledge_hits=len(knowledge_docs),
        sources=_source_titles(knowledge_docs),
        issues=issues,
    )


def boundary_from_evidence(evidence: EvidenceAssessment) -> dict[str, Any] | None:
    if evidence.sufficient:
        return None
    return {
        "code": "insufficient_evidence",
        "title": "证据不足，已触发安全边界",
        "message": "；".join(evidence.issues),
        "can_write_ehr": False,
    }


def blocked_evaluation(evidence: EvidenceAssessment) -> dict[str, Any]:
    issues = list(evidence.issues)
    return {
        "score": 0.0,
        "pass": False,
        "issues": issues,
        "critical": False,
        "blocked": True,
        "evidence_sufficient": False,
        "can_write_ehr": False,
        "checks": [],
        # Evidence is gated before any draft exists, so no credibility points
        # are awarded or deducted. Say so explicitly instead of showing a
        # misleading "0 分" quality verdict.
        "scoring": {
            "version": SCORING_VERSION,
            "kind": "not_scored",
            "scale": CREDIBILITY_SCALE,
            "points": 0,
            "max_points": CREDIBILITY_SCALE,
            "pass_threshold": CREDIBILITY_PASS_THRESHOLD,
            "pass": False,
            "veto": False,
            "blocked": True,
            "grade": "—",
            "grade_label": "未评分 · 已阻断",
            "headline": "证据门禁已阻断：未生成具体草案，不进入可信度评分",
            "disclaimer": CREDIBILITY_DISCLAIMER,
            "dimensions": [],
            "deductions": [],
            "veto_reasons": [],
        },
    }


def build_boundary_answer(evidence: EvidenceAssessment) -> str:
    """Return a deterministic, non-speculative answer when the gate blocks."""
    if not evidence.patient_verified:
        return (
            "## 患者信息\n\n"
            "- **未完成核验**：没有从患者档案库中确认本次问题对应的患者身份。\n"
            "- 在身份未核验前，不能把任何推测当作该患者的病情，也不能写入电子病历。\n\n"
            "## 指南依据\n\n"
            "- 本次未使用知识库内容生成临床建议。\n\n"
            "## 临床诊断建议\n\n"
            "- **安全边界：证据不足，不生成具体诊断、检查或治疗方案。**\n"
            "- 请核对患者 ID 或住院号，并从患者检索结果中选择已登记档案后重新发起任务。\n\n"
            "## 用药与随访注意\n\n"
            "- 在患者身份未核验前，不提供任何具体用药、停药或剂量调整建议。\n"
            "- 如患者病情紧急，请立即按院内急救流程线下处置。\n"
        )

    patient = evidence.patient or {}
    name = patient.get("name") or "已核验患者"
    patient_id = patient.get("patient_id") or evidence.patient_id or "未知"
    return (
        "## 患者信息\n\n"
        f"- 已核验患者档案：{name}（患者 ID：{patient_id}）。\n"
        "- 本次只确认身份，不据此推断未提供的病情信息。\n\n"
        "## 指南依据\n\n"
        "- **未命中**：当前医学知识库中没有与本问题直接相关、可引用的指南或规范依据。\n"
        "- 系统不会用模型记忆或库外内容替代知识库依据。\n\n"
        "## 临床诊断建议\n\n"
        "- **安全边界：证据不足，不生成具体诊断、检查或治疗方案。**\n"
        "- 请补充可核验的院内指南、专科意见或更具体的问题后重新发起。\n\n"
        "## 用药与随访注意\n\n"
        "- 在缺少可引用依据的情况下，不提供具体用药选择、剂量或停药建议。\n"
        "- 请由接诊医生结合床旁评估与院内规范独立决策；如病情紧急，立即按院内急救流程处置。\n"
    )
