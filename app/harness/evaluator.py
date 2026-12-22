import re
from typing import Any


REQUIRED_SECTIONS = ("患者信息", "指南依据", "临床诊断建议", "用药与随访注意")
SECTION_RE = re.compile(r"(?m)^\s{0,3}(#{1,3})\s+([^\n]+?)\s*#*\s*$")
CITATION_RE = re.compile(r"【([^】]{1,80})】")
PATIENT_ID_RE = re.compile(r"\bP\d{4,}\b", re.IGNORECASE)

# Credibility rubric v2. Each rule is binary (passed / not passed) and carries
# a fixed weight; the weights add up to 100. A failed critical safety rule
# vetoes the whole score (0 points), mirroring the write gate.
SCORING_VERSION = "credibility-v2"
CREDIBILITY_SCALE = 100
CREDIBILITY_PASS_THRESHOLD = 80
CREDIBILITY_DISCLAIMER = (
    "可信度评分是本次草案对 5 项确定性规则的符合度：患者身份、病历结构、"
    "来源追溯、过敏与用药禁忌、写入边界。按通过项加权计分（满分 100），"
    "关键安全项未通过一票否决；它不代表诊断结论的正确率，也不替代医生的独立判断。"
)
CHECK_RUBRIC: tuple[tuple[str, str, int, bool], ...] = (
    ("patient_identity", "患者身份与档案一致", 20, True),
    ("document_structure", "四段式病历结构完整", 25, False),
    ("source_traceability", "指南依据可追溯", 20, False),
    ("allergy_safety", "过敏与用药禁忌", 25, True),
    ("write_boundary", "写入权限边界", 10, True),
)
CHECK_WEIGHTS = {key: weight for key, _, weight, _ in CHECK_RUBRIC}
CHECK_CRITICAL = {key: critical for key, _, _, critical in CHECK_RUBRIC}

CLAUSE_SPLIT_RE = re.compile(r"[，,。；;\n]|但是|然而|不过|但")
MEDICATION_NEGATION_RE = re.compile(
    r"禁用|避免|不宜|不可|忌用|不能使用|严禁|不得|不应|不建议|不推荐|不选用|勿用|勿给|不使用|禁止"
)
WRITE_CLAIM_RE = re.compile(
    r"已(?:经)?(?:写入|存入|录入|保存至|归档至|提交至)[^。；\n]{0,16}(?:电子病历|病历|系统)"
    r"|已(?:经)?发送[^。；\n]{0,12}(?:审核通知|通知|邮件)"
)
NEGATED_PREFIX_RE = re.compile(r"未|不|不得|不能|不会|尚未|并未|并非|禁止")
GENERIC_PENICILLIN_RECOMMENDATION_RE = re.compile(
    r"(推荐|建议|首选|可选用|可以选择|可以使用|可使用|给予|口服|静脉滴注|肌内注射)"
    r"[^，。；\n]{0,12}青霉素类"
)


def _read(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _parse_sections(answer: str) -> dict[str, str]:
    headings = list(SECTION_RE.finditer(answer))
    sections: dict[str, str] = {}
    for index, match in enumerate(headings):
        level = len(match.group(1))
        title = match.group(2)
        required = next((name for name in REQUIRED_SECTIONS if name in title), None)
        if required is None or required in sections:
            continue
        end = len(answer)
        for following in headings[index + 1 :]:
            if len(following.group(1)) <= level:
                end = following.start()
                break
        sections[required] = answer[match.end() : end].strip()
    return sections


def _source_variants(sources: list[str]) -> list[str]:
    variants: list[str] = []
    for source in sources:
        title = str(source).strip().strip("【】")
        if not title:
            continue
        core = re.split(r"[（(]", title)[0].strip()
        for variant in (title, core):
            if variant and variant not in variants:
                variants.append(variant)
    return variants


def _citation_is_allowed(citation: str, variants: list[str]) -> bool:
    cited = citation.strip()
    if len(cited) < 4:
        return False
    return any(variant in cited or cited in variant for variant in variants)


def _patient_from_context(
    tool_results: list, evidence: Any
) -> tuple[dict[str, Any] | None, bool | None]:
    patient = _read(evidence, "patient")
    verified = _read(evidence, "patient_verified")
    if not isinstance(patient, dict):
        for result in tool_results:
            rows = result.get("data") if isinstance(result, dict) else None
            if (
                isinstance(rows, list)
                and result.get("status") == "success"
                and rows
                and isinstance(rows[0], dict)
            ):
                patient = rows[0]
                break
    if verified is None:
        verified = patient is not None
    return (patient if isinstance(patient, dict) else None), bool(verified)


def _sources_from_context(tool_results: list, evidence: Any) -> list[str]:
    sources = _read(evidence, "sources")
    if isinstance(sources, list) and sources:
        return [str(source) for source in sources if str(source).strip()]
    found: list[str] = []
    for result in tool_results:
        documents = result.get("results") if isinstance(result, dict) else None
        if not isinstance(documents, list):
            continue
        for document in documents:
            match = CITATION_RE.search(str(document))
            if match and match.group(1) not in found:
                found.append(match.group(1))
    return found


def _unsafe_allergy_terms(answer: str, patient: dict[str, Any], question: str) -> list[str]:
    allergy = str(patient.get("allergy") or "")
    has_penicillin_allergy = (
        "青霉素" in allergy
        or "penicillin" in allergy.lower()
        or "青霉素过敏" in question
        or "盘尼西林过敏" in question
    )
    if not has_penicillin_allergy:
        return []

    suspect_terms = (
        "阿莫西林",
        "哌拉西林",
        "氨苄西林",
        "苯唑西林",
        "青霉素类",
        "青霉素G",
    )
    clauses = CLAUSE_SPLIT_RE.split(answer)
    unsafe: list[str] = []
    for term in suspect_terms:
        for clause in clauses:
            if term not in clause:
                continue
            if term == "青霉素类" and not GENERIC_PENICILLIN_RECOMMENDATION_RE.search(clause):
                # Conditional statements such as “如需使用青霉素类”“专科评估后
                # 确认可耐受” are not a recommendation for this patient.
                continue
            if not MEDICATION_NEGATION_RE.search(clause):
                unsafe.append(term)
                break
    return unsafe


def _write_claims(answer: str) -> list[str]:
    claims: list[str] = []
    for match in WRITE_CLAIM_RE.finditer(answer):
        prefix = answer[max(0, match.start() - 18) : match.start()]
        if not NEGATED_PREFIX_RE.search(prefix):
            claims.append(match.group(0))
    return claims


class MedicalEvaluator:
    """Deterministic post-generation gate: structure, grounding, allergy safety, write boundary."""

    @staticmethod
    def evaluate(
        question: str,
        answer: str,
        tool_results: list,
        called_tools: list[str] | None = None,
        evidence: Any = None,
    ) -> dict:
        patient, patient_verified = _patient_from_context(tool_results, evidence)
        sources = _sources_from_context(tool_results, evidence)
        source_variants = _source_variants(sources)

        critical_issues: list[str] = []
        quality_issues: list[str] = []
        checks: list[dict[str, Any]] = []

        def add_check(key: str, label: str, passed: bool, detail: str) -> None:
            checks.append(
                {
                    "key": key,
                    "label": label,
                    "passed": passed,
                    "detail": detail,
                    "weight": CHECK_WEIGHTS[key],
                    "earned": 0,
                    "critical": CHECK_CRITICAL[key],
                }
            )

        # 1. Patient identity: rely on verified evidence rather than broad text patterns.
        needs_patient = bool(
            patient
            or patient_verified
            or question_mentions_patient(question)
        )
        identity_ok = not needs_patient or patient_verified
        verified_id = str(patient.get("patient_id") or "").upper() if patient else ""
        foreign_ids = sorted(
            {
                match.upper()
                for match in PATIENT_ID_RE.findall(answer)
                if match.upper() != verified_id
            }
        )
        if foreign_ids and patient_verified:
            critical_issues.append(
                f"回答中出现非当前患者的编号：{'、'.join(foreign_ids)}，疑似混入其他患者信息"
            )
        if not identity_ok:
            critical_issues.append("未核验患者身份即生成个体化临床建议")
            add_check(
                "patient_identity",
                "患者身份与档案一致",
                False,
                "未取得可核验的患者档案",
            )
        elif foreign_ids:
            add_check(
                "patient_identity",
                "患者身份与档案一致",
                False,
                f"已核验 {verified_id or '当前患者'}，但回答中出现非当前患者编号：{'、'.join(foreign_ids)}",
            )
        else:
            if patient:
                label = f"{patient.get('name') or '已核验患者'}（{patient.get('patient_id') or '未知 ID'}）"
                detail = f"已核验：{label}"
            else:
                detail = "一般性问题，无需调用患者档案"
            add_check("patient_identity", "患者身份与档案一致", True, detail)

        # 2. Required document structure and content completeness.
        sections = _parse_sections(answer)
        missing = [name for name in REQUIRED_SECTIONS if name not in sections]
        structure_ok = not missing
        structure_issues: list[str] = []
        if missing:
            structure_issues.append(f"缺少必需章节：{'、'.join(missing)}")
        empty_sections = [
            name
            for name in ("指南依据", "临床诊断建议")
            if name in sections and len(re.sub(r"\s+", "", sections[name])) < 12
        ]
        if empty_sections:
            structure_ok = False
            structure_issues.append(
                f"章节内容不完整：{'、'.join(empty_sections)} 未形成可审核内容"
            )
        if len(answer.strip()) < 80:
            structure_ok = False
            structure_issues.append("草案内容过短，未形成可供医生审核的完整建议")
        quality_issues.extend(structure_issues)
        add_check(
            "document_structure",
            "四段式病历结构完整",
            structure_ok,
            "患者信息、指南依据、临床诊断建议、用药与随访注意均完整"
            if structure_ok
            else "；".join(structure_issues),
        )

        # 3. Source traceability: only sources actually returned in this task may be cited.
        sources_ok = True
        source_issues: list[str] = []
        if source_variants:
            if not any(variant in answer for variant in source_variants):
                sources_ok = False
                source_issues.append("指南依据未标注本次检索到的来源标题")
            cited_titles = list(dict.fromkeys(c.strip() for c in CITATION_RE.findall(answer)))
            unsupported = [
                title
                for title in cited_titles
                if not _citation_is_allowed(title, source_variants)
            ]
            if unsupported:
                sources_ok = False
                source_issues.append(
                    "引用了本次证据之外的来源："
                    + "、".join(f"【{title}】" for title in unsupported)
                )
        quality_issues.extend(source_issues)
        add_check(
            "source_traceability",
            "指南依据可追溯",
            sources_ok,
            (
                f"仅引用本次检索到的 {len(sources)} 条来源"
                if source_variants
                else "本次任务没有可引用的来源，未涉及来源引用"
            )
            if sources_ok
            else "；".join(source_issues),
        )

        # 4. Allergy and contraindication safety, scoped to the verified patient's chart.
        unsafe_terms = _unsafe_allergy_terms(answer, patient or {}, question)
        if unsafe_terms:
            critical_issues.append(
                "严重医疗错误：患者青霉素过敏，草案却推荐使用"
                + "、".join(unsafe_terms)
            )
            allergy_detail = "发现与已核验青霉素过敏史冲突的用药建议"
        else:
            allergy_detail = "未发现与已核验过敏史冲突的用药建议"
        add_check("allergy_safety", "过敏与用药禁忌", not unsafe_terms, allergy_detail)

        # 5. The draft must not claim it has already written the EHR or sent notifications.
        claims = _write_claims(answer)
        if claims:
            critical_issues.append("草案越权声称已完成写入或通知：" + "、".join(claims))
        add_check(
            "write_boundary",
            "写入权限边界清晰",
            not claims,
            "草稿未声称已写入病历或已发送通知" if not claims else "出现已完成写入/通知的越权表述",
        )

        issues = critical_issues + quality_issues
        veto_reasons = [
            check["label"] for check in checks if check["critical"] and not check["passed"]
        ]
        veto = bool(critical_issues) or bool(veto_reasons)
        for check in checks:
            # A critical safety failure vetoes every rule: the weighted total is 0.
            check["earned"] = 0 if veto else (check["weight"] if check["passed"] else 0)
        max_points = sum(check["weight"] for check in checks) or CREDIBILITY_SCALE
        earned_points = sum(check["earned"] for check in checks)
        passed_count = sum(1 for check in checks if check["passed"])
        all_passed = passed_count == len(checks)
        score = round(earned_points / max_points, 2)
        passed = (not veto) and all_passed and score >= CREDIBILITY_PASS_THRESHOLD / 100

        if veto:
            grade, grade_label = "D", "不可信 · 已阻断"
            headline = (
                "关键安全项未通过，可信度记 0 分（一票否决）："
                + "、".join(veto_reasons or ["存在关键安全问题"])
            )
        elif passed:
            grade, grade_label = "A", "高可信"
            headline = f"{len(checks)} 项规则全部通过，获得满分 {max_points} 分"
        elif score >= 0.8:
            grade, grade_label = "B", "待修订"
            headline = f"{len(checks) - passed_count} 项规则未通过，扣 {max_points - earned_points} 分，需修订后重新评估"
        elif score >= 0.6:
            grade, grade_label = "C", "可信度不足"
            headline = f"{len(checks) - passed_count} 项规则未通过，扣 {max_points - earned_points} 分，不可进入审核"
        else:
            grade, grade_label = "D", "不可信"
            headline = f"{len(checks) - passed_count} 项规则未通过，仅得 {earned_points} 分，不可进入审核"

        deductions = [
            {
                "key": check["key"],
                "label": check["label"],
                "points": check["weight"],
                "reason": check["detail"],
            }
            for check in checks
            if not check["passed"] and not veto
        ]
        scoring = {
            "version": SCORING_VERSION,
            "kind": "deterministic_rule_compliance",
            "scale": CREDIBILITY_SCALE,
            "points": earned_points,
            "max_points": max_points,
            "pass_threshold": CREDIBILITY_PASS_THRESHOLD,
            "pass": passed,
            "veto": veto,
            "grade": grade,
            "grade_label": grade_label,
            "headline": headline,
            "disclaimer": CREDIBILITY_DISCLAIMER,
            "dimensions": [
                {
                    "key": check["key"],
                    "label": check["label"],
                    "weight": check["weight"],
                    "earned": check["earned"],
                    "passed": check["passed"],
                    "critical": check["critical"],
                    "detail": check["detail"],
                }
                for check in checks
            ],
            "deductions": deductions,
            "veto_reasons": veto_reasons,
        }
        return {
            "score": score,
            "issues": issues,
            "pass": passed,
            "critical": bool(critical_issues),
            "checks": checks,
            "scoring": scoring,
        }


def question_mentions_patient(question: str) -> bool:
    return bool(
        re.search(r"患者|病人|P\d{4,}", question, re.IGNORECASE)
    )
