<script setup lang="ts">
import {
  ArrowRight,
  BedDouble,
  Building2,
  CircleAlert,
  ClipboardCheck,
  FileText,
  History,
  LoaderCircle,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  UserRound,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import {
  getErrorMessage,
  isAbortError,
  streamConsultation,
} from '../api/client'
import type {
  BoundaryNotice,
  ConfirmDiagnosisResponse,
  DoctorProfile,
  Evaluation,
  EvidenceAssessment,
  Patient,
  ReportState,
  ReviewIntent,
  StepActivityRecord,
  StreamEvent,
  ThreadHistoryItem,
  ToolStep,
  WorkflowStep,
} from '../types'
import { formatPatientLabel } from '../utils/format'
import ConfirmDiagnosisModal from './ConfirmDiagnosisModal.vue'
import ReportPanel from './ReportPanel.vue'
import TaskHistory from './TaskHistory.vue'
import TaskCompletionCard from './TaskCompletionCard.vue'

const MAX_QUESTION_LENGTH = 4000

const promptChips = [
  '请重点评估当前病情与高危风险',
  '请说明建议补充的检查项目及理由',
  '请重点提示用药禁忌与随访要点',
]

const NOTIFY_STATUS_TEXT: Record<string, string> = {
  sent: '已送达',
  not_configured: '渠道未配置 · 未发送',
  unavailable: '渠道不可用 · 未发送',
  failed: '发送失败',
  not_requested: '未选择',
}

const DEFAULT_WORKFLOW_STEPS: WorkflowStep[] = [
  { key: 'intake', label: '接收医生输入', status: 'pending' },
  { key: 'verify_patient', label: '核验患者档案', status: 'pending' },
  { key: 'retrieve_evidence', label: '检索知识库证据', status: 'pending' },
  { key: 'boundary_gate', label: '证据与安全边界检查', status: 'pending' },
  { key: 'generation', label: '生成诊断建议草案', status: 'pending' },
  { key: 'evaluation', label: '质量与安全评估', status: 'pending' },
  { key: 'human_review', label: '等待医生审核', status: 'pending' },
  { key: 'ehr_write', label: '写入电子病历', status: 'pending' },
  { key: 'notify', label: '发送审核通知', status: 'pending' },
]

function createInitialWorkflow(): WorkflowStep[] {
  return DEFAULT_WORKFLOW_STEPS.map((step) => ({ ...step }))
}

const props = defineProps<{
  patient: Patient | null
  doctor: DoctorProfile | null
  reviewIntent: ReviewIntent
}>()

const threadStorageKey = computed(() =>
  props.doctor && props.patient
    ? `medical-harness.thread.${props.doctor.id}.${props.patient.patient_id}`
    : '',
)

const emit = defineEmits<{
  saved: [response: ConfirmDiagnosisResponse]
  browsePatients: []
  needDoctor: []
  openInbox: []
}>()

const question = ref('')
const questionError = ref('')
const touched = ref(false)
const textareaRef = ref<HTMLTextAreaElement | null>(null)

const answer = ref('')
const reportState = ref<ReportState>('idle')
const statusMessage = ref('')
const tools = ref<ToolStep[]>([])
const evaluation = ref<Evaluation | null>(null)
const errorMessage = ref('')
const cancelNotice = ref('')
const needHumanConfirm = ref(false)
const canWriteEhr = ref(false)
const taskId = ref<string | null>(null)
const evidence = ref<EvidenceAssessment | null>(null)
const boundary = ref<BoundaryNotice | null>(null)
const completion = ref<ConfirmDiagnosisResponse | null>(null)
const workflowSteps = ref<WorkflowStep[]>(createInitialWorkflow())
const reportPatientId = ref<string | null>(null)
const modalOpen = ref(false)
const threadId = ref<string | null>(null)
const contextHistory = ref<ThreadHistoryItem[]>([])
const submittedQuestion = ref('')
const stepActivities = ref<StepActivityRecord[]>([])
const historyRefreshKey = ref(0)

let abortController: AbortController | null = null
let runToken = 0
let activitySequence = 0

const isStreaming = computed(() => reportState.value === 'streaming')
const canConfirm = computed(
  () =>
    reportState.value === 'completed' &&
    props.reviewIntent === 'review' &&
    needHumanConfirm.value &&
    canWriteEhr.value &&
    !completion.value &&
    answer.value.trim().length > 0,
)
const selectedPatientLabel = computed(() => formatPatientLabel(props.patient))
const lastContextQuestion = computed(() => {
  const last = contextHistory.value[contextHistory.value.length - 1]
  return last?.question || ''
})
const hasAllergy = computed(() => {
  const allergy = props.patient?.allergy?.trim()
  return Boolean(allergy && !['无', '暂无', '无过敏史', '-'].includes(allergy))
})

function extractPatientId(text: string): string | null {
  const match = text.match(/P\d+/i)
  return match ? match[0].toUpperCase() : null
}

function buildPatientQuestion(patient: Patient): string {
  return `患者${patient.name}（患者ID:${patient.patient_id}，住院号:${patient.inpatient_no || '未知'}，${patient.department || '未知科室'}，${patient.age ?? '未知'}岁）过敏史：${patient.allergy || '未知'}，诊断：${patient.diagnosis || '未知'}，当前用药：${patient.medication || '未知'}，主诉：${patient.chief_complaint || '无'}。请检索指南并给出对应的临床诊断建议和用药注意。`
}

function clearReport() {
  answer.value = ''
  reportState.value = 'idle'
  statusMessage.value = ''
  tools.value = []
  evaluation.value = null
  errorMessage.value = ''
  cancelNotice.value = ''
  needHumanConfirm.value = false
  canWriteEhr.value = false
  taskId.value = null
  evidence.value = null
  boundary.value = null
  completion.value = null
  workflowSteps.value = createInitialWorkflow()
  reportPatientId.value = null
  modalOpen.value = false
  stepActivities.value = []
}

function appendActivity(step: string, title: string, detail = '', tone = 'info') {
  activitySequence += 1
  stepActivities.value.push({
    id: activitySequence,
    step,
    title,
    detail,
    tone,
    time: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
  })
}

function resetReport() {
  runToken += 1
  abortController?.abort()
  abortController = null
  clearReport()
}

function persistThread() {
  if (threadStorageKey.value && threadId.value) {
    localStorage.setItem(threadStorageKey.value, threadId.value)
  }
}

watch(
  () => `${props.doctor?.id || ''}:${props.patient?.patient_id || ''}`,
  () => {
    const key = threadStorageKey.value
    threadId.value = key ? localStorage.getItem(key) : null
    contextHistory.value = []
    submittedQuestion.value = ''
  },
  { immediate: true },
)

watch(
  () => props.patient,
  (patient, previousPatient) => {
    if (!patient) return
    if (previousPatient?.patient_id === patient.patient_id) return
    if (reportPatientId.value && reportPatientId.value !== patient.patient_id) {
      resetReport()
    }
    question.value = buildPatientQuestion(patient)
    touched.value = false
    questionError.value = ''
  },
  { immediate: true },
)

function validateQuestion(): boolean {
  const value = question.value.trim()
  let message = ''
  if (!value) {
    message = '请输入问诊问题后再生成诊断建议'
  } else if (value.length > MAX_QUESTION_LENGTH) {
    message = `问诊问题不能超过 ${MAX_QUESTION_LENGTH.toLocaleString()} 个字符`
  }
  questionError.value = message
  return !message
}

function onQuestionInput() {
  if (touched.value) validateQuestion()
}

function onQuestionBlur() {
  touched.value = true
  validateQuestion()
}

function addPrompt(prompt: string) {
  if (isStreaming.value) return
  const current = question.value.trim()
  if (current.includes(prompt)) {
    touched.value = true
    validateQuestion()
    return
  }
  const addition = current ? `\n补充关注：${prompt}` : prompt
  if (current.length + addition.length > MAX_QUESTION_LENGTH) {
    touched.value = true
    questionError.value = '已达到 4,000 字上限，请精简问题后再追加关注点'
    return
  }
  question.value = `${current}${addition}`
  touched.value = true
  questionError.value = ''
  nextTick(() => {
    const textarea = textareaRef.value
    if (!textarea) return
    textarea.focus()
    textarea.setSelectionRange(textarea.value.length, textarea.value.length)
  })
}

function handleStreamEvent(event: StreamEvent) {
  switch (event.type) {
    case 'thread':
      threadId.value = event.thread_id
      contextHistory.value = event.history.map((item) => ({ question: item.question }))
      persistThread()
      break
    case 'workflow':
      workflowSteps.value = event.steps
      break
    case 'status':
      statusMessage.value = event.message
      break
    case 'delta':
      answer.value += event.content
      break
    case 'reset':
      answer.value = ''
      evaluation.value = null
      break
    case 'tool_start':
      tools.value.push({
        name: event.name,
        label: event.label,
        state: 'active',
      })
      break
    case 'tool_end': {
      for (let index = tools.value.length - 1; index >= 0; index -= 1) {
        const step = tools.value[index]
        if (step.name === event.name && step.state === 'active') {
          step.state = 'done'
          step.status = event.status
          step.summary = event.summary
          break
        }
      }
      break
    }
    case 'evaluation':
      evaluation.value = event.evaluation
      break
    case 'step_activity':
      appendActivity(event.step, event.title, event.detail ?? '', event.status || 'info')
      break
    case 'done':
      evaluation.value = event.evaluation
      needHumanConfirm.value = event.need_human_confirm
      canWriteEhr.value = event.can_write_ehr
      taskId.value = event.task_id
      evidence.value = event.evidence ?? null
      boundary.value = event.boundary ?? null
      reportState.value = 'completed'
      statusMessage.value = ''
      if (event.thread_id) {
        threadId.value = event.thread_id
        persistThread()
      }
      if (event.task_id) historyRefreshKey.value += 1
      // Only passed turns become memory. Blocked attempts are excluded both in
      // the backend history query and in the local conversation counter.
      if (event.can_write_ehr && submittedQuestion.value) {
        contextHistory.value = [
          ...contextHistory.value,
          { question: submittedQuestion.value },
        ].slice(-6)
      }
      if (event.can_write_ehr && event.need_human_confirm) {
        if (props.reviewIntent === 'review') {
          modalOpen.value = true
        } else {
          workflowSteps.value = workflowSteps.value.map((step) =>
            ['human_review', 'ehr_write', 'notify'].includes(step.key)
              ? { ...step, status: 'skipped' }
              : step,
          )
          appendActivity(
            'human_review',
            '仅生成参考草案',
            '本次任务选择了“仅生成参考草案，不入病历”：不进入人工审核，不写入病历，也不发送审核通知',
            'info',
          )
        }
      }
      break
    case 'error':
      break
  }
}

async function submit() {
  touched.value = true
  if (!validateQuestion()) {
    await nextTick()
    textareaRef.value?.focus()
    return
  }
  if (reportState.value === 'streaming') return
  if (!props.doctor) {
    emit('needDoctor')
    return
  }

  const token = ++runToken
  const controller = new AbortController()
  abortController = controller
  submittedQuestion.value = question.value.trim()
  reportPatientId.value = props.patient?.patient_id ?? extractPatientId(question.value) ?? 'unbound'
  answer.value = ''
  evaluation.value = null
  needHumanConfirm.value = false
  canWriteEhr.value = false
  taskId.value = null
  evidence.value = null
  boundary.value = null
  completion.value = null
  workflowSteps.value = createInitialWorkflow()
  tools.value = []
  stepActivities.value = []
  errorMessage.value = ''
  cancelNotice.value = ''
  statusMessage.value = '正在连接临床助手…'
  reportState.value = 'streaming'
  modalOpen.value = false

  try {
    await streamConsultation(
      question.value.trim(),
      (event) => {
        if (token === runToken) handleStreamEvent(event)
      },
      controller.signal,
      {
        doctorId: props.doctor?.id ?? null,
        patientId: props.patient?.patient_id ?? null,
        threadId: threadId.value,
      },
    )
  } catch (error) {
    if (token !== runToken) return
    if (isAbortError(error)) {
      reportState.value = 'cancelled'
      statusMessage.value = ''
      cancelNotice.value = '本次生成已停止，您可以调整问题后重新发起问诊。'
      const activeStep = workflowSteps.value.find((step) => step.status === 'active')
      if (activeStep) appendActivity(activeStep.key, '医生已停止生成', cancelNotice.value, 'warning')
    } else {
      reportState.value = 'error'
      statusMessage.value = ''
      errorMessage.value = getErrorMessage(error, '生成失败，请稍后重试。')
      const activeStep = workflowSteps.value.find((step) => step.status === 'active')
      if (activeStep) appendActivity(activeStep.key, '生成中断', errorMessage.value, 'warning')
    }
  } finally {
    if (token === runToken) {
      abortController = null
      if (reportState.value === 'streaming') {
        reportState.value = 'error'
        statusMessage.value = ''
        errorMessage.value ||= '生成过程提前结束，请重试。'
      }
    }
  }
}

function stopGeneration() {
  abortController?.abort()
}

function startNewConversation() {
  if (isStreaming.value) return
  runToken += 1
  abortController?.abort()
  abortController = null
  if (threadStorageKey.value) localStorage.removeItem(threadStorageKey.value)
  threadId.value = null
  contextHistory.value = []
  submittedQuestion.value = ''
  clearReport()
  question.value = props.patient ? buildPatientQuestion(props.patient) : ''
  touched.value = false
  questionError.value = ''
}

function openConfirm() {
  if (canConfirm.value) modalOpen.value = true
}

function onSaved(response: ConfirmDiagnosisResponse) {
  modalOpen.value = false
  needHumanConfirm.value = false
  canWriteEhr.value = false
  completion.value = response
  const notifyStatus = response.workflow?.notify === 'warning' ? 'warning' : 'done'
  workflowSteps.value = workflowSteps.value.map((step) => {
    if (step.key === 'human_review' || step.key === 'ehr_write') return { ...step, status: 'done' }
    if (step.key === 'notify') return { ...step, status: notifyStatus }
    return step
  })
  const reviewer = response.reviewer || props.doctor?.name || '当前医生'
  const recordId = response.writer_result?.record_id
  const savedPatient = response.patient ?? evidence.value?.patient ?? props.patient
  const savedPatientLabel = formatPatientLabel(savedPatient) || response.patient_id || '患者'
  appendActivity('human_review', '医生已确认审核稿', `由 ${reviewer} 完成最终人工审核并确认提交`, 'done')
  appendActivity(
    'ehr_write',
    '电子病历写入成功',
    `已写入诊断记录${recordId ? ` #${recordId}` : ''}；患者：${savedPatientLabel}；确认医生：${reviewer}`,
    'done',
  )
  const requested = (response.notifications ?? []).filter((item) => item.requested)
  if (requested.length === 0) {
    appendActivity(
      'notify',
      '未选择额外审核通知',
      '本次审核未勾选医生邮箱或站内消息，不发送审核通知；病历已正常写入',
      'info',
    )
  } else {
    for (const item of requested) {
      const channel = item.channel === 'email' ? '医生邮箱' : item.channel === 'in_app' ? '站内消息' : item.channel
      const statusText = NOTIFY_STATUS_TEXT[item.status] ?? item.status
      appendActivity(
        'notify',
        `审核通知 · ${channel} · ${statusText}`,
        [item.recipient ? `接收方：${item.recipient}` : '', item.message].filter(Boolean).join('；'),
        item.status === 'sent' ? 'done' : 'warning',
      )
    }
  }
  historyRefreshKey.value += 1
  emit('saved', response)
}

onBeforeUnmount(() => {
  runToken += 1
  abortController?.abort()
})
</script>

<template>
  <section class="consult-panel" aria-label="AI 问诊与诊断建议">
    <div class="consult-layout">
      <div class="composer-column">
        <section class="panel-card composer-card" aria-labelledby="composer-title">
          <div class="section-heading">
            <span class="section-icon" aria-hidden="true"><Sparkles :size="21" /></span>
            <div>
              <span class="eyebrow">AI CONSULTATION</span>
              <h2 id="composer-title">发起一次有依据的问诊</h2>
              <p>按任务编排依次完成患者核验、证据检索、安全边界检查、草案生成与人工审核。</p>
            </div>
          </div>

          <div v-if="patient" class="patient-context">
            <div class="context-head">
              <span class="context-avatar" aria-hidden="true">{{ patient.name?.slice(0, 1) }}</span>
              <div class="context-identity">
                <div class="context-name-row">
                  <strong>{{ patient.name }}</strong>
                  <span>{{ patient.gender }} · {{ patient.age }} 岁</span>
                </div>
                <div class="context-id-row mono">
                  {{ patient.patient_id }} · {{ patient.inpatient_no || '无住院号' }}
                </div>
              </div>
              <button
                type="button"
                class="text-button"
                :disabled="isStreaming"
                @click="emit('browsePatients')"
              >
                更换患者
              </button>
            </div>
            <div class="context-facts">
              <span><Building2 :size="13" aria-hidden="true" />{{ patient.department || '未填写科室' }}</span>
              <span><BedDouble :size="13" aria-hidden="true" />{{ patient.bed_no || '未填写床位' }}</span>
              <span :class="hasAllergy ? 'is-alert' : 'is-clear'">
                <ShieldAlert v-if="hasAllergy" :size="13" aria-hidden="true" />
                <ShieldCheck v-else :size="13" aria-hidden="true" />
                {{ hasAllergy ? `过敏：${patient.allergy}` : '无已知过敏' }}
              </span>
            </div>
            <div class="context-diagnosis">
              <span>主要诊断与当前用药</span>
              <p>{{ patient.diagnosis || '未填写诊断' }} · {{ patient.medication || '未填写用药' }}</p>
            </div>
          </div>

          <div v-else class="unbound-context">
            <span class="unbound-icon" aria-hidden="true"><UserRound :size="20" /></span>
            <div>
              <strong>尚未选择患者档案</strong>
              <p>可先在患者检索中选择档案，或在问题中注明患者 ID（如 P1001）。</p>
            </div>
            <button type="button" class="btn btn-outline btn-small" @click="emit('browsePatients')">
              <Search :size="14" aria-hidden="true" />
              选择患者
            </button>
          </div>

          <div
            v-if="patient && doctor"
            class="task-intent"
            :class="reviewIntent === 'review' ? 'is-review' : 'is-draft'"
          >
            <span class="task-intent-icon" aria-hidden="true">
              <ClipboardCheck v-if="reviewIntent === 'review'" :size="17" />
              <FileText v-else :size="17" />
            </span>
            <div>
              <strong>
                {{ selectedPatientLabel }} ·
                {{ reviewIntent === 'review' ? '审核并写入电子病历任务' : '仅生成参考草案任务' }}
              </strong>
              <p v-if="reviewIntent === 'review'">
                草案生成并通过评估后，将自动打开 {{ doctor.name }} 的审核窗口；写入前须再次确认。
              </p>
              <p v-else>本次仅输出带证据边界的参考草案，不进入病历审核，也不会发送通知。</p>
            </div>
          </div>

          <div
            v-if="contextHistory.length > 0"
            class="memory-bar"
            aria-label="当前患者会话上下文"
          >
            <span class="memory-icon" aria-hidden="true"><History :size="17" /></span>
            <div class="memory-copy">
              <strong v-if="contextHistory.length > 0">
                当前患者会话已有 {{ contextHistory.length }} 轮对话记忆
              </strong>
              <strong v-else>已恢复该患者的历史会话</strong>
              <p v-if="lastContextQuestion">上一问：{{ lastContextQuestion }}</p>
              <p v-else>下一问将自动承接同一患者的上文，无需重复粘贴病史。</p>
            </div>
            <button
              type="button"
              class="memory-reset"
              :disabled="isStreaming"
              @click="startNewConversation"
            >
              <RotateCcw :size="13" aria-hidden="true" />
              开启新会话
            </button>
          </div>

          <form class="question-form" novalidate @submit.prevent="submit">
            <div class="label-row">
              <label class="field-label" for="consult-question">
                问诊问题
                <span class="required-mark" aria-hidden="true">*</span>
                <span class="required-hint">必填</span>
              </label>
              <span class="char-count" :class="{ 'is-near-limit': question.length > 3600 }">
                {{ question.length.toLocaleString() }} / 4,000
              </span>
            </div>
            <textarea
              id="consult-question"
              ref="textareaRef"
              v-model="question"
              class="question-input"
              :class="{ 'has-error': questionError, 'is-readonly': isStreaming }"
              name="consult-question"
              rows="7"
              :maxlength="MAX_QUESTION_LENGTH"
              required
              :readonly="isStreaming"
              aria-required="true"
              :aria-invalid="Boolean(questionError)"
              :aria-describedby="questionError ? 'consult-question-error' : 'consult-question-help'"
              placeholder="描述患者情况、想重点了解的问题，例如：请评估当前病情，并提示下一步检查与用药注意事项。"
              @blur="onQuestionBlur"
              @input="onQuestionInput"
            ></textarea>
            <p v-if="questionError" id="consult-question-error" class="field-error" role="alert">
              <CircleAlert :size="14" aria-hidden="true" />
              {{ questionError }}
            </p>
            <p v-else id="consult-question-help" class="field-help">
              问题越具体，建议越有针对性；生成期间问题将暂时锁定
            </p>

            <div class="prompt-block">
              <span class="prompt-label">补充关注点</span>
              <div class="prompt-chips">
                <button
                  v-for="prompt in promptChips"
                  :key="prompt"
                  type="button"
                  class="prompt-chip"
                  :disabled="isStreaming"
                  @click="addPrompt(prompt)"
                >
                  + {{ prompt }}
                </button>
              </div>
            </div>

            <button type="submit" class="btn btn-primary ask-button" :disabled="isStreaming">
              <LoaderCircle v-if="isStreaming" class="spin" :size="18" aria-hidden="true" />
              <Sparkles v-else :size="17" aria-hidden="true" />
              <span>{{ isStreaming ? '正在生成，请稍候…' : '生成诊断建议草案' }}</span>
              <ArrowRight v-if="!isStreaming" :size="17" aria-hidden="true" />
            </button>

            <p class="composer-note">
              <ShieldCheck :size="14" aria-hidden="true" />
              证据不足时自动阻断；仅经医生最终确认后才写入病历
            </p>
          </form>
        </section>

        <div class="composer-aside">
          <span class="composer-aside-icon" aria-hidden="true"><Stethoscope :size="17" /></span>
          <p>
            <strong>临床使用提示</strong>
            请核对患者身份、过敏史与指南依据；如评测提示风险，请先修订草案再决定是否写入病历。
          </p>
        </div>
      </div>

      <div class="report-column">
        <ReportPanel
          :answer="answer"
          :state="reportState"
          :status-message="statusMessage"
          :tools="tools"
          :evaluation="evaluation"
          :error-message="errorMessage"
          :cancel-notice="cancelNotice"
          :can-confirm="canConfirm"
          :workflow-steps="workflowSteps"
          :boundary="boundary"
          :review-intent="reviewIntent"
          :patient-label="selectedPatientLabel"
          :evidence="evidence"
          :step-activities="stepActivities"
          @stop="stopGeneration"
          @retry="submit"
          @confirm="openConfirm"
        />
        <TaskCompletionCard
          v-if="completion"
          :response="completion"
          :patient="completion?.patient ?? evidence?.patient ?? patient"
          @open-inbox="emit('openInbox')"
        />
      </div>
    </div>

    <TaskHistory :doctor="doctor" :refresh-key="historyRefreshKey" />

    <ConfirmDiagnosisModal
      :open="modalOpen"
      :task-id="taskId"
      :patient="evidence?.patient ?? patient"
      :doctor="doctor"
      :draft="answer"
      :evidence="evidence"
      :evaluation="evaluation"
      @close="modalOpen = false"
      @saved="onSaved"
    />
  </section>
</template>

<style scoped>
.consult-layout {
  display: grid;
  grid-template-columns: minmax(330px, 0.74fr) minmax(0, 1.46fr);
  align-items: start;
  gap: 20px;
}

.report-column {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.composer-column {
  position: sticky;
  top: 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.composer-card {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.patient-context {
  padding: 15px;
  border: 1px solid rgba(13, 107, 91, 0.14);
  border-radius: 16px;
  background:
    radial-gradient(circle at 100% 0%, rgba(221, 239, 231, 0.8), transparent 45%),
    #f8faf5;
}

.context-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.context-avatar {
  width: 38px;
  height: 38px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 12px;
  background: linear-gradient(145deg, #e3f1eb, #fbf6ec);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 19px;
  font-weight: 700;
  box-shadow: inset 0 0 0 1px rgba(13, 107, 91, 0.1);
}

.context-identity {
  flex: 1;
  min-width: 0;
}

.context-name-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 7px;
}

.context-name-row strong {
  color: var(--ink);
  font-size: 15.5px;
  font-weight: 750;
}

.context-name-row span {
  color: var(--muted);
  font-size: 12px;
}

.context-id-row {
  margin-top: 3px;
  color: var(--muted);
  font-size: 10.5px;
  overflow-wrap: anywhere;
}

.text-button {
  flex: 0 0 auto;
  padding: 5px 4px;
  border: 0;
  background: none;
  color: var(--brand);
  font: inherit;
  font-size: 11.5px;
  font-weight: 650;
  cursor: pointer;
}

.text-button:hover:not(:disabled) {
  color: var(--brand-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.text-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.context-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 7px 12px;
  margin-top: 12px;
  padding-top: 11px;
  border-top: 1px dashed rgba(28, 103, 88, 0.16);
}

.context-facts span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--muted-strong);
  font-size: 11.5px;
}

.context-facts span.is-alert {
  color: #a44831;
  font-weight: 650;
}

.context-facts span.is-clear {
  color: #296f60;
}

.context-diagnosis {
  margin-top: 11px;
  padding: 10px 11px;
  border-radius: 10px;
  background: rgba(255, 255, 252, 0.7);
}

.context-diagnosis span {
  color: var(--muted);
  font-size: 10.5px;
  letter-spacing: 0.04em;
}

.context-diagnosis p {
  margin: 3px 0 0;
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.6;
}

.unbound-context {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 13px;
  border: 1px dashed #cfddd6;
  border-radius: 14px;
  background: #fafbf7;
}

.unbound-icon {
  width: 35px;
  height: 35px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: var(--brand-wash);
  color: var(--brand);
}

.unbound-context > div {
  flex: 1;
  min-width: 0;
}

.unbound-context strong {
  display: block;
  color: var(--ink-soft);
  font-size: 12.5px;
}

.unbound-context p {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.55;
}

.task-intent {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 11px 12px;
  border: 1px solid rgba(13, 107, 91, 0.14);
  border-radius: 13px;
  background: linear-gradient(100deg, rgba(230, 243, 236, 0.86), rgba(251, 249, 241, 0.72));
}

.task-intent.is-draft {
  border-color: rgba(183, 128, 61, 0.2);
  background: linear-gradient(100deg, rgba(252, 243, 230, 0.88), rgba(252, 249, 242, 0.72));
}

.task-intent-icon {
  width: 29px;
  height: 29px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fffefa;
  color: var(--brand);
  box-shadow: 0 3px 10px rgba(20, 63, 53, 0.05);
}

.is-draft .task-intent-icon {
  color: #9b6a2f;
}

.task-intent strong {
  display: block;
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 750;
}

.task-intent p {
  margin: 3px 0 0;
  color: var(--muted-strong);
  font-size: 10.5px;
  line-height: 1.6;
}

.memory-bar {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 10px 11px;
  border: 1px solid rgba(34, 99, 129, 0.15);
  border-radius: 13px;
  background: linear-gradient(100deg, rgba(235, 244, 247, 0.86), rgba(250, 250, 244, 0.72));
}

.memory-icon {
  width: 29px;
  height: 29px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fffefa;
  color: #356c82;
  box-shadow: 0 3px 10px rgba(27, 70, 87, 0.06);
}

.memory-copy {
  flex: 1;
  min-width: 0;
}

.memory-copy strong {
  display: block;
  color: #2c5c70;
  font-size: 11.5px;
  font-weight: 750;
  line-height: 1.55;
}

.memory-copy p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: #587481;
  font-size: 10px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.memory-reset {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 5px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: #3f6e82;
  font: inherit;
  font-size: 10px;
  font-weight: 650;
  cursor: pointer;
}

.memory-reset:hover:not(:disabled) {
  background: rgba(255, 255, 252, 0.78);
  color: #26556a;
}

.memory-reset:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.question-form {
  display: flex;
  flex-direction: column;
}

.label-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.char-count {
  color: var(--muted);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.char-count.is-near-limit {
  color: #a56523;
  font-weight: 650;
}

.question-input {
  width: 100%;
  min-height: 166px;
  margin-top: 2px;
  padding: 13px 14px;
  border: 1px solid #cbdad3;
  border-radius: 13px;
  outline: 0;
  background: #fff;
  color: var(--ink);
  font: inherit;
  font-size: 13.5px;
  line-height: 1.75;
  resize: vertical;
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease;
}

.question-input::placeholder {
  color: #91a39d;
}

.question-input:focus {
  border-color: rgba(12, 111, 95, 0.68);
  box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.09);
}

.question-input.has-error {
  border-color: #c96255;
  box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.08);
}

.question-input.is-readonly {
  background: #f8faf6;
  color: var(--muted-strong);
}

.prompt-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 6px;
}

.prompt-label {
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.prompt-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.prompt-chip {
  padding: 6px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fbfcf8;
  color: var(--muted-strong);
  font: inherit;
  font-size: 10.5px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background 140ms ease,
    color 140ms ease;
}

.prompt-chip:hover:not(:disabled) {
  border-color: rgba(13, 107, 91, 0.3);
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.prompt-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ask-button {
  width: 100%;
  min-height: 48px;
  justify-content: center;
  margin-top: 19px;
}

.composer-note {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  margin: 11px 0 0;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.5;
  text-align: center;
}

.composer-note :deep(svg) {
  flex: 0 0 auto;
  color: var(--brand);
}

.composer-aside {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 3px 6px;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.65;
}

.composer-aside-icon {
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: rgba(229, 240, 234, 0.9);
  color: var(--brand);
}

.composer-aside p {
  margin: 0;
}

.composer-aside strong {
  display: block;
  margin-bottom: 1px;
  color: var(--muted-strong);
  font-size: 11.5px;
  font-weight: 700;
}

@media (max-width: 1024px) {
  .consult-layout {
    grid-template-columns: 1fr;
  }

  .composer-column {
    position: static;
  }
}

@media (max-width: 560px) {
  .unbound-context {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .unbound-context .btn {
    width: 100%;
    justify-content: center;
  }
}
</style>
