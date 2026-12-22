import html
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any

from markdown_it import MarkdownIt

from app.services.workflow_repository import create_notification


logger = logging.getLogger(__name__)
_markdown = MarkdownIt("commonmark", {"html": False, "breaks": True, "linkify": True})


def _patient_label(patient: dict[str, Any]) -> str:
    department = str(patient.get("department") or "未填写科室").strip()
    name = str(patient.get("name") or patient.get("patient_id") or "患者").strip()
    record_no = str(patient.get("inpatient_no") or patient.get("patient_id") or "无住院号").strip()
    return f"{department}-{name}（{record_no}）"


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    username: str
    password: str
    sender: str
    starttls: bool
    use_ssl: bool
    timeout: float

    @property
    def configured(self) -> bool:
        return bool(self.host)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_smtp_settings() -> SmtpSettings:
    use_ssl = _env_bool("SMTP_USE_SSL", False)
    return SmtpSettings(
        host=(os.getenv("SMTP_HOST") or "").strip(),
        port=int(os.getenv("SMTP_PORT") or ("465" if use_ssl else "587")),
        username=(os.getenv("SMTP_USERNAME") or "").strip(),
        password=os.getenv("SMTP_PASSWORD") or "",
        sender=(os.getenv("SMTP_FROM") or os.getenv("SMTP_USERNAME") or "no-reply@medical-harness.local").strip(),
        starttls=_env_bool("SMTP_STARTTLS", not use_ssl),
        use_ssl=use_ssl,
        timeout=float(os.getenv("SMTP_TIMEOUT_SECONDS", "10")),
    )


def _build_review_email(
    *,
    task: dict[str, Any],
    doctor: dict[str, Any],
    patient: dict[str, Any],
    advice: str,
    writer_result: dict[str, Any],
) -> tuple[str, str, str]:
    patient_name = patient.get("name") or patient.get("patient_id") or "患者"
    patient_id = patient.get("patient_id") or task.get("patient_id") or ""
    patient_label = _patient_label(patient)
    doctor_name = doctor.get("name") or "医生"
    completed_at = writer_result.get("created_at") or ""
    subject = f"【临床智助】诊断建议审核完成 · {patient_label}"
    plain = "\n".join(
        [
            "临床智助 · 诊断建议审核完成通知",
            "",
            f"患者：{patient_label}",
            f"患者 ID：{patient_id}；姓名：{patient_name}",
            f"科室 / 床位：{patient.get('department') or '未提供'} / {patient.get('bed_no') or '未提供'}",
            f"过敏史：{patient.get('allergy') or '未提供'}",
            f"确认医生：{doctor_name}",
            f"审核完成时间：{completed_at}",
            f"审核任务编号：{task['id']}",
            f"病历记录编号：{writer_result.get('record_id') or '未返回'}",
            "",
            "以下为经医生审核并正式写入电子病历的诊断建议：",
            "",
            advice.strip(),
            "",
            "---",
            "本邮件包含医疗敏感信息，请仅限授权人员查阅并妥善保管。",
            "本邮件由临床智助任务编排系统自动发送。",
        ]
    )

    rendered_advice = _markdown.render(advice)
    escaped = {
        "subject": html.escape(subject),
        "doctor": html.escape(doctor_name),
        "patient_name": html.escape(str(patient_name)),
        "patient_label": html.escape(patient_label),
        "patient_id": html.escape(str(patient_id)),
        "inpatient_no": html.escape(str(patient.get("inpatient_no") or "未提供")),
        "department": html.escape(str(patient.get("department") or "未提供")),
        "bed_no": html.escape(str(patient.get("bed_no") or "未提供")),
        "allergy": html.escape(str(patient.get("allergy") or "未提供")),
        "completed_at": html.escape(str(completed_at)),
        "task_id": html.escape(str(task["id"])),
        "record_id": html.escape(str(writer_result.get("record_id") or "未返回")),
    }
    html_body = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped['subject']}</title>
  <style>
    body {{ margin: 0; padding: 0; background: #f2f4ef; color: #2c463f; font-family: "Microsoft YaHei", "PingFang SC", Arial, sans-serif; }}
    .wrap {{ width: 100%; padding: 28px 12px; }}
    .card {{ max-width: 720px; margin: 0 auto; overflow: hidden; border: 1px solid #dfe6df; border-radius: 18px; background: #fffefa; }}
    .header {{ padding: 26px 30px; background: linear-gradient(135deg, #0d6b5b, #0a4d42); color: #fffdf8; }}
    .brand {{ margin: 0 0 8px; font-size: 12px; letter-spacing: 2px; opacity: .78; }}
    .header h1 {{ margin: 0; font-size: 23px; line-height: 1.45; font-weight: 700; }}
    .content {{ padding: 26px 30px; }}
    .lead {{ margin: 0 0 18px; font-size: 14px; line-height: 1.8; color: #50675f; }}
    .meta {{ width: 100%; margin: 0 0 22px; border: 1px solid #e2e9e2; border-radius: 12px; border-collapse: separate; border-spacing: 0; background: #f9fbf7; }}
    .meta td {{ padding: 9px 12px; border-bottom: 1px solid #e8eee8; font-size: 12.5px; line-height: 1.65; vertical-align: top; }}
    .meta tr:last-child td {{ border-bottom: 0; }}
    .meta .label {{ width: 100px; color: #6a7d77; white-space: nowrap; }}
    .section-title {{ margin: 0 0 10px; color: #17342e; font-size: 16px; font-weight: 700; }}
    .report {{ padding: 4px 2px; font-size: 14px; line-height: 1.85; color: #2c463f; }}
    .report h1, .report h2, .report h3 {{ color: #17342e; line-height: 1.5; }}
    .report h2 {{ margin: 24px 0 10px; padding-bottom: 8px; border-bottom: 1px solid #dce4dc; font-size: 18px; }}
    .report h3 {{ margin: 18px 0 6px; padding-left: 9px; border-left: 3px solid #cf7d50; font-size: 15px; }}
    .report strong {{ color: #17342e; }}
    .report blockquote {{ margin: 12px 0; padding: 10px 14px; border-left: 3px solid #0d6b5b; background: #e7f2ec; border-radius: 0 9px 9px 0; }}
    .report table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    .report th, .report td {{ padding: 7px 9px; border: 1px solid #dce4dc; text-align: left; vertical-align: top; }}
    .report th {{ background: #edf5f0; }}
    .report code {{ padding: 1px 4px; border-radius: 4px; background: #edf3ed; color: #8b4b34; }}
    .notice {{ margin-top: 22px; padding: 12px 14px; border-radius: 11px; background: #fcf4e5; color: #7f5b27; font-size: 12px; line-height: 1.7; }}
    .footer {{ padding: 16px 30px 20px; border-top: 1px solid #e9eee8; color: #6a7d77; font-size: 11px; line-height: 1.7; text-align: center; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <div class="header">
        <p class="brand">CLINICAL COPILOT · HUMAN REVIEW</p>
        <h1>诊断建议已审核并写入电子病历</h1>
      </div>
      <div class="content">
        <p class="lead">本次诊断建议已完成人工审核，并通过任务编排写入电子病历。以下是本次审核信息副本，请由授权医务人员查收。</p>
        <table class="meta" role="presentation">
          <tr><td class="label">患者</td><td><strong>{escaped['patient_label']}</strong> · 患者 ID {escaped['patient_id']}</td></tr>
          <tr><td class="label">科室 / 床位</td><td>{escaped['department']} / {escaped['bed_no']}</td></tr>
          <tr><td class="label">过敏史</td><td><strong>{escaped['allergy']}</strong></td></tr>
          <tr><td class="label">确认医生</td><td>{escaped['doctor']}</td></tr>
          <tr><td class="label">完成时间</td><td>{escaped['completed_at']}</td></tr>
          <tr><td class="label">任务 / 记录</td><td>任务 {escaped['task_id']} · 病历记录 #{escaped['record_id']}</td></tr>
        </table>
        <h2 class="section-title">审核后的诊断建议</h2>
        <div class="report">{rendered_advice}</div>
        <div class="notice"><strong>隐私与安全提示：</strong>本邮件包含医疗敏感信息，仅限授权人员查阅并妥善保管。AI 生成内容为辅助草案，最终由确认医生独立审核并承担临床决策责任。</div>
      </div>
      <div class="footer">本邮件由临床智助任务编排系统自动发送，请勿直接回复。<br>医疗智能知识库 · 仅供医疗专业人员辅助参考</div>
    </div>
  </div>
</body>
</html>"""
    return subject, plain, html_body


def _deliver_smtp(message: EmailMessage, settings: SmtpSettings) -> None:
    if settings.use_ssl:
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.host,
            settings.port,
            timeout=settings.timeout,
            context=ssl.create_default_context(),
        )
    else:
        server = smtplib.SMTP(settings.host, settings.port, timeout=settings.timeout)
    try:
        server.ehlo()
        if settings.starttls and not settings.use_ssl:
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        if settings.username:
            server.login(settings.username, settings.password)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            server.close()


def send_review_email(
    *,
    task: dict[str, Any],
    doctor: dict[str, Any],
    patient: dict[str, Any],
    advice: str,
    writer_result: dict[str, Any],
) -> dict[str, Any]:
    """Attempt real SMTP delivery. Never claim success without server acceptance."""
    recipient = (doctor.get("email") or "").strip()
    if not recipient:
        return {"status": "unavailable", "message": "当前医生未登记邮箱，邮件未发送"}
    try:
        settings = load_smtp_settings()
    except Exception:
        logger.exception("Invalid SMTP configuration")
        return {
            "status": "failed",
            "message": "邮件服务配置无效，审核信息未发送到邮箱；请检查 SMTP 配置",
        }
    if not settings.configured:
        return {
            "status": "not_configured",
            "message": "SMTP 邮件服务尚未配置，审核信息未发送到邮箱",
        }

    subject, plain, html_body = _build_review_email(
        task=task,
        doctor=doctor,
        patient=patient,
        advice=advice,
        writer_result=writer_result,
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.sender
    message["To"] = recipient
    message["X-Auto-Response-Suppress"] = "All"
    message.set_content(plain)
    message.add_alternative(html_body, subtype="html")
    try:
        _deliver_smtp(message, settings)
    except Exception:
        logger.exception("Review email delivery failed for task %s", task.get("id"))
        return {
            "status": "failed",
            "message": "邮件服务未能完成投递，审核记录已保存；请稍后重试或联系管理员",
        }
    return {
        "status": "sent",
        "message": f"审核信息已发送到 {recipient}",
    }


def finalize_review_notifications(
    *,
    task: dict[str, Any],
    doctor: dict[str, Any],
    patient: dict[str, Any],
    advice: str,
    writer_result: dict[str, Any],
    notify_email: bool,
    notify_in_app: bool,
) -> list[dict[str, Any]]:
    subject, plain, _ = _build_review_email(
        task=task,
        doctor=doctor,
        patient=patient,
        advice=advice,
        writer_result=writer_result,
    )
    outcomes: list[dict[str, Any]] = []

    if notify_email:
        delivery = send_review_email(
            task=task,
            doctor=doctor,
            patient=patient,
            advice=advice,
            writer_result=writer_result,
        )
        recipient = doctor.get("email")
        record = create_notification(
            doctor_id=doctor["id"],
            task_id=task["id"],
            patient_id=patient["patient_id"],
            channel="email",
            recipient=recipient,
            subject=subject,
            body=plain,
            status=delivery["status"],
            error_message=None if delivery["status"] == "sent" else delivery["message"],
        )
        outcomes.append(
            {
                "channel": "email",
                "requested": True,
                "status": delivery["status"],
                "recipient": recipient,
                "message": delivery["message"],
                "notification_id": record["id"],
            }
        )
    else:
        outcomes.append(
            {
                "channel": "email",
                "requested": False,
                "status": "not_requested",
                "recipient": doctor.get("email"),
                "message": "未选择邮箱通知",
            }
        )

    if notify_in_app:
        patient_label = _patient_label(patient)
        in_app_subject = f"诊断建议审核完成 · {patient_label}"
        in_app_body = (
            f"患者：{patient_label}\n"
            f"确认医生：{doctor.get('name') or '医生'}\n"
            f"审核时间：{writer_result.get('created_at') or ''}\n"
            f"审核任务：{task['id']}\n\n{advice.strip()}"
        )
        record = create_notification(
            doctor_id=doctor["id"],
            task_id=task["id"],
            patient_id=patient["patient_id"],
            channel="in_app",
            recipient=doctor["id"],
            subject=in_app_subject,
            body=in_app_body,
            status="sent",
        )
        outcomes.append(
            {
                "channel": "in_app",
                "requested": True,
                "status": "sent",
                "recipient": doctor["id"],
                "message": "站内消息已送达您的消息中心",
                "notification_id": record["id"],
            }
        )
    else:
        outcomes.append(
            {
                "channel": "in_app",
                "requested": False,
                "status": "not_requested",
                "recipient": doctor["id"],
                "message": "未选择站内消息通知",
            }
        )
    return outcomes
