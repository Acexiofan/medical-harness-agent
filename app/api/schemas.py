from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(
        min_length=1,
        max_length=4000,
        description="医生输入的问诊问题",
        examples=["请结合患者 P1001 的病情，给出下一步检查与用药注意事项。"],
    )
    doctor_id: str | None = Field(
        default=None, max_length=64, description="当前医生 ID（用于审核任务归属）"
    )
    patient_id: str | None = Field(
        default=None, max_length=64, description="已选择的患者 ID（由服务端再次核验）"
    )
    thread_id: str | None = Field(
        default=None, max_length=64, description="同一医生、同一患者的会话线程编号"
    )


class ConfirmDiagnosisRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    task_id: str = Field(min_length=1, max_length=64, description="审核任务编号")
    diagnosis_advice: str = Field(
        min_length=1, max_length=20000, description="经医生审核的诊断建议"
    )
    confirmed: bool = Field(default=False, description="医生是否已确认写入病历")
    doctor_id: str = Field(min_length=1, max_length=64, description="当前医生 ID")
    notify_email: bool = Field(default=False, description="是否将审核信息发送到医生邮箱")
    notify_in_app: bool = Field(default=False, description="是否发送到医生系统内消息通知")


class ConsultationResponse(BaseModel):
    answer: str
    evaluation: dict | None = None
    need_human_confirm: bool
    diagnosis_advice: list = Field(default_factory=list)
    task_id: str | None = None
    can_write_ehr: bool = False
    evidence: dict | None = None
    boundary: dict | None = None
    thread_id: str | None = None
    context_turns: int = 0


class ConfirmDiagnosisResponse(BaseModel):
    status: str
    message: str | None = None
    task_id: str | None = None
    task_status: str | None = None
    patient_id: str | None = None
    patient: dict | None = None
    reviewer: str | None = None
    doctor: dict | None = None
    writer_result: dict | None = None
    notifications: list = Field(default_factory=list)
    completed_at: str | None = None
    workflow: dict | None = None
