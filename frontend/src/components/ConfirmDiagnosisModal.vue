<script setup lang="ts">
import {
  ArrowRight,
  Bell,
  ChevronLeft,
  CircleAlert,
  ClipboardCheck,
  Eye,
  FileText,
  LoaderCircle,
  LockKeyhole,
  Mail,
  PencilLine,
  ShieldAlert,
  ShieldCheck,
  Stethoscope,
  TriangleAlert,
  X,
} from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'

import { confirmDiagnosis, getErrorMessage } from '../api/client'
import type {
  ConfirmDiagnosisResponse,
  DoctorProfile,
  Evaluation,
  EvidenceAssessment,
  Patient,
} from '../types'
import { formatPatientLabel } from '../utils/format'
import { renderMarkdown } from '../utils/markdown'
import AppModal from './AppModal.vue'

type Step = 'edit' | 'review'
type AdviceMode = 'preview' | 'edit'

const props = defineProps<{
  open: boolean
  taskId: string | null
  patient: Patient | null
  doctor: DoctorProfile | null
  draft: string
  evidence: EvidenceAssessment | null
  evaluation: Evaluation | null
}>()

const emit = defineEmits<{
  close: []
  saved: [response: ConfirmDiagnosisResponse]
}>()

const step = ref<Step>('edit')
const busy = ref(false)
const submitError = ref('')
const adviceError = ref('')
const formRef = ref<HTMLFormElement | null>(null)
const reviewConfirmRef = ref<HTMLButtonElement | null>(null)
const advice = ref('')
const adviceMode = ref<AdviceMode>('preview')
const notifyEmail = ref(false)
const notifyInApp = ref(false)

const patient = computed(() => props.patient ?? props.evidence?.patient ?? null)
const patientLabel = computed(() => formatPatientLabel(patient.value) || patient.value?.name || '未核验患者')
const previewHtml = computed(() => renderMarkdown(advice.value))
const emailAvailable = computed(() => Boolean(props.doctor?.email?.trim()))
const hasAllergy = computed(() => {
  const value = patient.value?.allergy?.trim()
  return Boolean(value && !['无', '暂无', '无过敏史', '-'].includes(value))
})
const reviewStamp = new Date().toLocaleString('zh-CN', { hour12: false })

const notificationSummary = computed(() => {
  const choices: string[] = []
  if (emailAvailable.value && notifyEmail.value) choices.push(`邮箱 ${props.doctor?.email}`)
  if (notifyInApp.value) choices.push('系统内消息')
  return choices.length > 0 ? choices : ['不额外发送审核通知']
})

watch(
  () => props.open,
  (open) => {
    if (!open) return
    busy.value = false
    submitError.value = ''
    adviceError.value = ''
    step.value = 'edit'
    adviceMode.value = 'preview'
    advice.value = props.draft.trim()
    notifyEmail.value = false
    notifyInApp.value = false
  },
  { immediate: true },
)

function validateAdvice(): boolean {
  const value = advice.value.trim()
  let message = ''
  if (!value) {
    message = '请输入或完善诊断建议内容'
  } else if (value.length > 20000) {
    message = '诊断建议内容不能超过 20,000 个字符'
  }
  adviceError.value = message
  return !message
}

function onAdviceInput() {
  if (adviceError.value) validateAdvice()
  if (submitError.value) submitError.value = ''
}

async function goReview() {
  submitError.value = ''
  if (!props.taskId || !props.doctor || !patient.value) {
    submitError.value = '审核任务、当前医生或已核验患者信息缺失，请关闭后重新发起任务。'
    return
  }
  if (!validateAdvice()) {
    adviceMode.value = 'edit'
    await nextTick()
    const textarea = formRef.value?.querySelector<HTMLTextAreaElement>('#confirm-advice')
    textarea?.focus()
    return
  }
  step.value = 'review'
  await nextTick()
  reviewConfirmRef.value?.focus()
}

async function backToEdit() {
  step.value = 'edit'
  adviceMode.value = 'edit'
  submitError.value = ''
  await nextTick()
  const textarea = formRef.value?.querySelector<HTMLTextAreaElement>('#confirm-advice')
  if (textarea) {
    textarea.focus()
    textarea.setSelectionRange(0, 0)
    textarea.scrollTop = 0
  }
}

async function confirmWrite() {
  if (busy.value) return
  if (!props.taskId || !props.doctor || !patient.value) {
    submitError.value = '审核任务或医生信息缺失，请关闭后重新发起任务。'
    return
  }
  if (!validateAdvice()) {
    step.value = 'edit'
    adviceMode.value = 'edit'
    return
  }
  busy.value = true
  submitError.value = ''
  try {
    const response = await confirmDiagnosis({
      task_id: props.taskId,
      diagnosis_advice: advice.value.trim(),
      confirmed: true,
      doctor_id: props.doctor.id,
      notify_email: emailAvailable.value && notifyEmail.value,
      notify_in_app: notifyInApp.value,
    })
    emit('saved', response)
  } catch (error) {
    submitError.value = getErrorMessage(error, '写入病历失败，请稍后重试。')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppModal
    :open="open"
    labelled-by="confirm-diagnosis-title"
    :busy="busy"
    @close="emit('close')"
  >
    <div class="confirm-modal">
      <header class="confirm-header">
        <div class="confirm-title-group">
          <span class="confirm-icon" aria-hidden="true"><ClipboardCheck :size="22" /></span>
          <div>
            <span class="eyebrow">HUMAN REVIEW · 医生最终审核</span>
            <h2 id="confirm-diagnosis-title">审核诊断建议并入病历</h2>
          </div>
        </div>
        <button
          type="button"
          class="modal-close"
          aria-label="关闭审核窗口"
          :disabled="busy"
          @click="emit('close')"
        >
          <X :size="20" aria-hidden="true" />
        </button>
      </header>

      <ol class="step-bar" aria-label="确认步骤">
        <li :class="{ 'is-active': step === 'edit', 'is-done': step === 'review' }">
          <span class="step-number">1</span>
          <span class="step-copy">
            <strong>核对与编辑</strong>
            <small>核对患者、医生、证据与建议内容</small>
          </span>
        </li>
        <li class="step-connector" aria-hidden="true"></li>
        <li :class="{ 'is-active': step === 'review' }">
          <span class="step-number">2</span>
          <span class="step-copy">
            <strong>最终确认</strong>
            <small>查看审核稿并确认写入与通知</small>
          </span>
        </li>
      </ol>

      <form
        v-if="step === 'edit'"
        ref="formRef"
        class="confirm-body"
        novalidate
        @submit.prevent="goReview"
      >
        <div class="confirm-intro">
          <LockKeyhole :size="17" aria-hidden="true" />
          <p>
            AI 仅生成待审核草案。患者与医生信息已由系统核验并锁定；请重点核对诊断建议内容，
            并选择审核完成后是否需要同步发送通知。
          </p>
        </div>

        <div v-if="evaluation && !evaluation.pass" class="inline-alert is-error" role="alert">
          <CircleAlert :size="18" aria-hidden="true" />
          <div>
            <strong>质量评估未通过，当前不应写入病历</strong>
            <p>{{ evaluation.issues.join('；') || '请核对患者信息、过敏禁忌与建议内容。' }}</p>
          </div>
        </div>

        <div class="identity-grid">
          <section class="identity-card" aria-label="已核验患者">
            <div class="identity-card-head">
              <span class="identity-avatar" aria-hidden="true">{{ patient?.name?.slice(0, 1) || '患' }}</span>
              <div>
                <span class="identity-role">已核验患者 · PATIENT</span>
                <h3>{{ patient?.name || '未核验' }} <small>{{ patient?.gender }} · {{ patient?.age }} 岁</small></h3>
              </div>
            </div>
            <dl class="identity-facts">
              <div>
                <dt>患者 ID</dt>
                <dd class="mono">{{ patient?.patient_id || '—' }}</dd>
              </div>
              <div>
                <dt>住院号</dt>
                <dd class="mono">{{ patient?.inpatient_no || '—' }}</dd>
              </div>
              <div>
                <dt>科室 / 床位</dt>
                <dd>{{ patient?.department || '—' }} · {{ patient?.bed_no || '—' }}</dd>
              </div>
            </dl>
            <span class="allergy-badge" :class="hasAllergy ? 'is-alert' : 'is-clear'">
              <ShieldAlert v-if="hasAllergy" :size="13" aria-hidden="true" />
              <ShieldCheck v-else :size="13" aria-hidden="true" />
              {{ hasAllergy ? `过敏史：${patient?.allergy}` : '无已知药物过敏' }}
            </span>
          </section>

          <section class="identity-card is-doctor" aria-label="当前确认医生">
            <div class="identity-card-head">
              <span class="identity-avatar is-doctor" aria-hidden="true"><Stethoscope :size="20" /></span>
              <div>
                <span class="identity-role">当前确认医生 · REVIEWER</span>
                <h3>{{ doctor?.name || '未选择医生' }} <small>{{ doctor?.title || '医生' }}</small></h3>
              </div>
            </div>
            <dl class="identity-facts">
              <div>
                <dt>所在科室</dt>
                <dd>{{ doctor?.department || '—' }}</dd>
              </div>
              <div>
                <dt>审核通知邮箱</dt>
                <dd :class="{ 'is-missing': !emailAvailable }">{{ doctor?.email || '未登记邮箱' }}</dd>
              </div>
            </dl>
            <span class="doctor-seal">
              <ShieldCheck :size="13" aria-hidden="true" />
              确认医生将随病历一并记录
            </span>
          </section>
        </div>

        <div class="evidence-strip">
          <span class="evidence-strip-icon" aria-hidden="true"><ShieldCheck :size="19" /></span>
          <div class="evidence-strip-copy">
            <strong>证据门禁已通过</strong>
            <p>
              已核验患者档案，并在医学知识库中命中 {{ evidence?.knowledge_hits ?? 0 }} 条直接相关的可引用依据。
            </p>
            <div v-if="evidence?.sources?.length" class="source-chips">
              <span v-for="source in evidence.sources" :key="source">{{ source }}</span>
            </div>
          </div>
        </div>

        <section class="editor-section" aria-labelledby="confirm-advice-label">
          <div class="editor-head">
            <div class="label-row">
              <label id="confirm-advice-label" class="field-label" for="confirm-advice">
                审核后的诊断建议
                <span class="required-mark" aria-hidden="true">*</span>
                <span class="required-hint">必填</span>
              </label>
              <span class="char-count">{{ advice.length.toLocaleString() }} / 20,000</span>
            </div>
            <div class="advice-mode-tabs" role="tablist" aria-label="诊断建议显示方式">
              <button
                type="button"
                role="tab"
                class="advice-mode-button"
                :class="{ 'is-active': adviceMode === 'preview' }"
                :aria-selected="adviceMode === 'preview'"
                @click="adviceMode = 'preview'"
              >
                <Eye :size="14" aria-hidden="true" />
                排版预览
              </button>
              <button
                type="button"
                role="tab"
                class="advice-mode-button"
                :class="{ 'is-active': adviceMode === 'edit' }"
                :aria-selected="adviceMode === 'edit'"
                @click="adviceMode = 'edit'"
              >
                <PencilLine :size="14" aria-hidden="true" />
                编辑内容
              </button>
            </div>
          </div>
          <div
            v-if="adviceMode === 'preview' && advice.trim()"
            class="advice-preview markdown-body"
            role="document"
            aria-labelledby="confirm-advice-label"
            v-html="previewHtml"
          ></div>
          <div
            v-else-if="adviceMode === 'preview'"
            class="advice-preview-empty"
            role="status"
          >
            <FileText :size="23" aria-hidden="true" />
            <span>暂无审核稿内容，请切换到“编辑内容”填写诊断建议。</span>
          </div>
          <textarea
            v-else
            id="confirm-advice"
            v-model="advice"
            class="text-input advice-input"
            :class="{ 'has-error': adviceError }"
            name="confirm-advice"
            rows="10"
            maxlength="20000"
            required
            aria-required="true"
            :aria-invalid="Boolean(adviceError)"
            :aria-describedby="adviceError ? 'confirm-advice-error' : 'confirm-advice-help'"
            placeholder="请输入或编辑要写入病历的诊断建议"
            @blur="validateAdvice"
            @input="onAdviceInput"
          ></textarea>
          <p v-if="adviceError" id="confirm-advice-error" class="field-error" role="alert">
            <CircleAlert :size="14" aria-hidden="true" />
            {{ adviceError }}
          </p>
          <p v-else id="confirm-advice-help" class="field-help">
            {{
              adviceMode === 'preview'
                ? '当前以美化排版预览；点击“编辑内容”可修改 Markdown 原文'
                : '支持 Markdown 文本；保存后可切换“排版预览”查看美化效果'
            }}
          </p>
        </section>

        <section class="delivery-section" aria-labelledby="delivery-title">
          <div class="delivery-heading">
            <div>
              <span class="eyebrow">POST-REVIEW DELIVERY</span>
              <h3 id="delivery-title">审核信息通知（可选）</h3>
              <p>病历写入成功后，是否将本次审核信息同步发送到以下渠道？</p>
            </div>
            <span class="delivery-optional">由您选择</span>
          </div>

          <div class="delivery-options">
            <label
              class="delivery-choice"
              :class="{
                'is-disabled': !emailAvailable,
                'is-selected': emailAvailable && notifyEmail,
              }"
            >
              <input
                v-model="notifyEmail"
                type="checkbox"
                :disabled="!emailAvailable"
                name="notify-email"
              />
              <span class="choice-check" aria-hidden="true"></span>
              <span class="choice-icon" aria-hidden="true"><Mail :size="18" /></span>
              <span class="choice-copy">
                <strong>发送到医生邮箱</strong>
                <small v-if="emailAvailable">{{ doctor?.email }}</small>
                <small v-else>当前医生未登记邮箱，无法选择邮件通知</small>
              </span>
              <span class="choice-status">
                {{ !emailAvailable ? '不可用' : notifyEmail ? '将发送' : '不发送' }}
              </span>
            </label>

            <label class="delivery-choice" :class="{ 'is-selected': notifyInApp }">
              <input v-model="notifyInApp" type="checkbox" name="notify-in-app" />
              <span class="choice-check" aria-hidden="true"></span>
              <span class="choice-icon" aria-hidden="true"><Bell :size="18" /></span>
              <span class="choice-copy">
                <strong>发送到系统内消息通知</strong>
                <small>审核信息将进入 {{ doctor?.name || '当前医生' }} 的站内消息中心</small>
              </span>
              <span class="choice-status">{{ notifyInApp ? '将发送' : '不发送' }}</span>
            </label>
          </div>
        </section>

        <div v-if="submitError" class="inline-alert is-error" role="alert">
          <CircleAlert :size="18" aria-hidden="true" />
          <div>
            <strong>暂未进入最终确认</strong>
            <p>{{ submitError }}</p>
          </div>
        </div>

        <footer class="confirm-actions">
          <button type="button" class="btn btn-ghost" :disabled="busy" @click="emit('close')">
            暂不写入
          </button>
          <button type="submit" class="btn btn-primary">
            <span>下一步：预览审核稿</span>
            <ArrowRight :size="16" aria-hidden="true" />
          </button>
        </footer>
      </form>

      <div v-else class="confirm-body">
        <div class="review-warning" role="note">
          <TriangleAlert :size="20" aria-hidden="true" />
          <div>
            <strong>即将为 {{ patientLabel }} 写入电子病历</strong>
            <p>请再次核对患者科室、姓名、住院号、审核稿内容与通知选择。提交后不可在本页面撤销。</p>
          </div>
        </div>

        <div class="review-summary">
          <div class="summary-card">
            <span class="summary-label">患者 · PATIENT</span>
            <strong>{{ patientLabel }}</strong>
            <small>患者 ID {{ patient?.patient_id || '—' }} · {{ patient?.bed_no || '未填写床位' }}</small>
          </div>
          <div class="summary-card">
            <span class="summary-label">确认医生 · REVIEWER</span>
            <strong>{{ doctor?.name }}</strong>
            <small>{{ doctor?.department || '—' }} · {{ doctor?.title || '医生' }}</small>
          </div>
        </div>

        <div class="review-delivery-summary">
          <span class="summary-delivery-icon" aria-hidden="true"><Bell :size="17" /></span>
          <div class="summary-delivery-copy">
            <span class="summary-label">审核信息通知 · DELIVERY</span>
            <div class="notification-summary">
              <span v-for="item in notificationSummary" :key="item">{{ item }}</span>
            </div>
          </div>
          <span class="summary-delivery-note">按第一步选择执行</span>
        </div>

        <section class="review-paper" aria-labelledby="review-advice-title">
          <div class="paper-masthead">
            <div class="paper-brand">
              <span class="paper-brand-mark" aria-hidden="true"><FileText :size="17" /></span>
              <div>
                <span>CLINICAL REVIEW COPY</span>
                <strong id="review-advice-title">电子病历审核稿</strong>
              </div>
            </div>
            <span class="paper-stamp">待医生最终确认</span>
          </div>

          <div class="paper-patient-line">
            <span><strong>{{ patientLabel }}</strong> · {{ patient?.gender }} · {{ patient?.age }} 岁</span>
            <span class="mono">患者 ID {{ patient?.patient_id }} · {{ patient?.bed_no || '未填写床位' }}</span>
            <span v-if="hasAllergy" class="paper-allergy">过敏：{{ patient?.allergy }}</span>
          </div>

          <div class="review-content markdown-body" v-html="previewHtml"></div>

          <div class="paper-footer">
            <span>确认医生：{{ doctor?.name || '—' }}</span>
            <span>审核方式：人工复核后写入</span>
            <span>预览时间：{{ reviewStamp }}</span>
          </div>
        </section>

        <div v-if="submitError" class="inline-alert is-error" role="alert">
          <CircleAlert :size="18" aria-hidden="true" />
          <div>
            <strong>暂未写入</strong>
            <p>{{ submitError }}</p>
          </div>
        </div>

        <footer class="confirm-actions">
          <button type="button" class="btn btn-outline" :disabled="busy" @click="backToEdit">
            <ChevronLeft :size="16" aria-hidden="true" />
            返回修改
          </button>
          <button
            ref="reviewConfirmRef"
            type="button"
            class="btn btn-confirm"
            :disabled="busy"
            @click="confirmWrite"
          >
            <LoaderCircle v-if="busy" class="spin" :size="17" aria-hidden="true" />
            <ShieldCheck v-else :size="17" aria-hidden="true" />
            <span>{{ busy ? '正在写入并处理通知…' : '确认写入病历' }}</span>
          </button>
        </footer>
      </div>
    </div>
  </AppModal>
</template>

<style scoped>
.confirm-modal {
  display: flex;
  flex-direction: column;
  max-height: min(94vh, 960px);
}

.confirm-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 22px 24px 18px;
  border-bottom: 1px solid var(--line-soft);
  background:
    radial-gradient(circle at 100% 0%, rgba(219, 236, 228, 0.8), transparent 48%),
    #fdfefb;
}

.confirm-title-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.confirm-icon {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: linear-gradient(145deg, #117564, #0a574a);
  color: #f8f4e9;
  box-shadow: 0 8px 18px rgba(11, 95, 81, 0.18);
}

.confirm-title-group h2 {
  margin: 2px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 750;
  letter-spacing: 0.02em;
}

.modal-close {
  width: 35px;
  height: 35px;
  display: grid;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: rgba(255, 255, 252, 0.74);
  color: var(--muted-strong);
  cursor: pointer;
}

.modal-close:hover:not(:disabled) {
  background: #fff;
  color: var(--ink);
}

.modal-close:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.step-bar {
  display: flex;
  align-items: center;
  gap: 11px;
  margin: 0;
  padding: 13px 24px;
  border-bottom: 1px solid var(--line-soft);
  background: #f9faf6;
  list-style: none;
}

.step-bar li:not(.step-connector) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  opacity: 0.55;
}

.step-bar li.is-active,
.step-bar li.is-done {
  opacity: 1;
}

.step-number {
  width: 24px;
  height: 24px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid #cbd8d2;
  border-radius: 50%;
  background: #fff;
  color: var(--muted);
  font-family: var(--font-serif);
  font-size: 11px;
  font-weight: 700;
}

.is-active .step-number,
.is-done .step-number {
  border-color: var(--brand);
  background: var(--brand);
  color: #fff;
}

.step-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.step-copy strong {
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 700;
}

.step-copy small {
  color: var(--muted);
  font-size: 10.5px;
}

.step-connector {
  flex: 1;
  min-width: 20px;
  height: 1px;
  background: repeating-linear-gradient(90deg, #c9d7d0 0 4px, transparent 4px 8px);
}

.confirm-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 24px 24px;
  overflow-y: auto;
  background: #fffefa;
}

.confirm-intro {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 11px 13px;
  border: 1px solid rgba(14, 110, 94, 0.13);
  border-radius: 12px;
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.confirm-intro :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
}

.confirm-intro p {
  margin: 0;
  font-size: 12px;
  line-height: 1.65;
}

.identity-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.identity-card {
  padding: 14px;
  border: 1px solid var(--line-soft);
  border-radius: 15px;
  background: linear-gradient(145deg, #fafcf8, #fdfaf3);
}

.identity-card.is-doctor {
  background: linear-gradient(145deg, #f8fbf6, #fbf6ee);
}

.identity-card-head {
  display: flex;
  align-items: center;
  gap: 9px;
}

.identity-avatar {
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: linear-gradient(145deg, #def0e8, #fbf6ec);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 18px;
  font-weight: 700;
}

.identity-avatar.is-doctor {
  color: var(--brand);
}

.identity-role {
  display: block;
  color: var(--muted);
  font-size: 9px;
  font-weight: 650;
  letter-spacing: 0.07em;
}

.identity-card h3 {
  margin: 1px 0 0;
  color: var(--ink);
  font-size: 14px;
  font-weight: 750;
}

.identity-card h3 small {
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 500;
}

.identity-facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 10px;
  margin: 12px 0 10px;
}

.identity-facts dt {
  color: var(--muted);
  font-size: 9.5px;
  letter-spacing: 0.03em;
}

.identity-facts dd {
  margin: 2px 0 0;
  color: var(--ink-soft);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.identity-facts dd.is-missing {
  color: #95652f;
}

.allergy-badge,
.doctor-seal {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 7px;
  border-radius: 999px;
  background: #edf6f2;
  color: #2a6f60;
  font-size: 10px;
  font-weight: 650;
  line-height: 1.4;
}

.allergy-badge.is-alert {
  background: #fcf0ea;
  color: #a44831;
}

.doctor-seal {
  background: #f1f5ef;
  color: #496b61;
}

.evidence-strip {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 11px 13px;
  border: 1px solid rgba(28, 126, 103, 0.16);
  border-radius: 13px;
  background: linear-gradient(100deg, rgba(234, 246, 239, 0.86), rgba(252, 251, 244, 0.72));
}

.evidence-strip-icon {
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fffefa;
  color: #218068;
}

.evidence-strip-copy {
  min-width: 0;
}

.evidence-strip-copy strong {
  color: #215f52;
  font-size: 12px;
  font-weight: 750;
}

.evidence-strip-copy p {
  margin: 2px 0 0;
  color: var(--muted-strong);
  font-size: 10.5px;
  line-height: 1.55;
}

.source-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 6px;
}

.source-chips span {
  padding: 2px 7px;
  border: 1px solid rgba(14, 107, 91, 0.12);
  border-radius: 6px;
  background: rgba(255, 255, 252, 0.75);
  color: #356357;
  font-size: 9.5px;
  font-weight: 600;
}

.label-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.editor-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-bottom: 8px;
}

.editor-head .label-row {
  flex: 1;
  min-width: 210px;
}

.advice-mode-tabs {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  background: #f4f7f2;
}

.advice-mode-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 29px;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--muted-strong);
  font: inherit;
  font-size: 10.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    background 140ms ease,
    color 140ms ease,
    box-shadow 140ms ease;
}

.advice-mode-button:hover:not(.is-active) {
  color: var(--brand-strong);
}

.advice-mode-button.is-active {
  background: #fffefa;
  color: var(--brand-strong);
  box-shadow: 0 2px 7px rgba(17, 57, 48, 0.08);
}

.char-count {
  color: var(--muted);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.text-input {
  width: 100%;
  min-height: 43px;
  padding: 0 13px;
  border: 1px solid #cddbd5;
  border-radius: 11px;
  outline: 0;
  background: #fff;
  color: var(--ink);
  font: inherit;
  font-size: 13.5px;
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease;
}

.text-input:focus {
  border-color: rgba(12, 111, 95, 0.68);
  box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.09);
}

.text-input.has-error {
  border-color: #c96255;
  box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.08);
}

.advice-input {
  min-height: 210px;
  padding: 12px 13px;
  line-height: 1.72;
  resize: vertical;
}

.advice-preview {
  max-height: 320px;
  min-height: 210px;
  padding: 17px 20px 19px;
  overflow-y: auto;
  border: 1px solid #d6e2da;
  border-radius: 13px;
  background:
    linear-gradient(180deg, rgba(255, 254, 250, 0.96), rgba(251, 248, 240, 0.72));
  font-size: 13.5px;
  line-height: 1.84;
  scrollbar-width: thin;
  scrollbar-color: #c3d4cc transparent;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.75);
}

.advice-preview.markdown-body h1 {
  font-size: 20px;
}

.advice-preview.markdown-body h2 {
  margin: 21px 0 10px;
}

.advice-preview-empty {
  min-height: 210px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  padding: 24px;
  border: 1px dashed #d5e0d9;
  border-radius: 13px;
  background: #fbfcf8;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
  text-align: center;
}

.advice-preview-empty :deep(svg) {
  flex: 0 0 auto;
  color: var(--brand);
}

.delivery-section {
  padding: 14px;
  border: 1px solid var(--line-soft);
  border-radius: 15px;
  background: #fbfcf8;
}

.delivery-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.delivery-heading h3 {
  margin: 2px 0 0;
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 750;
}

.delivery-heading p {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.55;
}

.delivery-optional {
  flex: 0 0 auto;
  padding: 3px 7px;
  border-radius: 999px;
  background: #f5eee2;
  color: #8d632d;
  font-size: 9.5px;
  font-weight: 650;
}

.delivery-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 11px;
}

.delivery-choice {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 10px;
  border: 1px solid #dce5df;
  border-radius: 12px;
  background: #fffefa;
  cursor: pointer;
  transition:
    border-color 150ms ease,
    background 150ms ease,
    box-shadow 150ms ease;
}

.delivery-choice.is-selected {
  border-color: rgba(13, 107, 91, 0.38);
  background: #f2f9f5;
  box-shadow: 0 0 0 3px rgba(13, 107, 91, 0.06);
}

.delivery-choice.is-disabled {
  background: #f5f6f2;
  cursor: not-allowed;
  opacity: 0.72;
}

.delivery-choice input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
}

.delivery-choice:focus-within {
  outline: 2px solid rgba(13, 107, 91, 0.5);
  outline-offset: 2px;
}

.choice-check {
  width: 17px;
  height: 17px;
  flex: 0 0 auto;
  border: 1.5px solid #b6c8c0;
  border-radius: 5px;
  background: #fff;
  position: relative;
}

.is-selected .choice-check {
  border-color: var(--brand);
  background: var(--brand);
}

.is-selected .choice-check::after {
  content: '';
  position: absolute;
  left: 4px;
  top: 1px;
  width: 6px;
  height: 10px;
  border: solid #fff;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}

.choice-icon {
  width: 29px;
  height: 29px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: var(--brand-wash);
  color: var(--brand);
}

.choice-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.choice-copy strong {
  color: var(--ink-soft);
  font-size: 11px;
  font-weight: 700;
  line-height: 1.45;
}

.choice-copy small {
  color: var(--muted);
  font-size: 9.5px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.choice-status {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 9.5px;
  font-weight: 650;
}

.is-selected .choice-status {
  color: var(--brand-strong);
}

.confirm-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 2px;
}

.inline-alert {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 12px 13px;
  border: 1px solid rgba(194, 85, 68, 0.2);
  border-radius: 12px;
  background: #fdf0eb;
  color: #9f4132;
  font-size: 12.5px;
  line-height: 1.6;
}

.inline-alert :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
}

.inline-alert strong {
  display: block;
  font-size: 13px;
}

.inline-alert p {
  margin: 2px 0 0;
}

.review-warning {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 13px 15px;
  border: 1px solid rgba(183, 122, 47, 0.24);
  border-radius: 13px;
  background: #fcf4e5;
  color: #815b22;
}

.review-warning :deep(svg) {
  flex: 0 0 auto;
  margin-top: 1px;
}

.review-warning strong {
  display: block;
  font-size: 13px;
  font-weight: 750;
}

.review-warning p {
  margin: 3px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
}

.review-summary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 11px 13px;
  border: 1px solid var(--line-soft);
  border-radius: 13px;
  background: #fafcf8;
}

.summary-label {
  display: block;
  color: var(--muted);
  font-size: 9.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.summary-card strong {
  color: var(--ink);
  font-size: 13px;
  font-weight: 750;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.summary-card small {
  display: block;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.55;
}

.review-delivery-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 13px;
  border: 1px solid rgba(13, 107, 91, 0.14);
  border-radius: 13px;
  background: linear-gradient(100deg, rgba(234, 245, 239, 0.86), rgba(252, 250, 244, 0.8));
}

.summary-delivery-icon {
  width: 31px;
  height: 31px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fffefa;
  color: var(--brand);
  box-shadow: 0 3px 9px rgba(17, 57, 48, 0.05);
}

.summary-delivery-copy {
  flex: 1;
  min-width: 0;
}

.summary-delivery-note {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 9.5px;
  white-space: nowrap;
}

.notification-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
}

.notification-summary span {
  padding: 2px 7px;
  border: 1px solid rgba(13, 107, 91, 0.11);
  border-radius: 6px;
  background: #fffefa;
  color: var(--brand-strong);
  font-size: 10px;
  font-weight: 650;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.review-paper {
  overflow: hidden;
  border: 1px solid #dbe3db;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 10px 25px rgba(22, 62, 53, 0.055);
}

.paper-masthead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 17px;
  border-bottom: 1px solid var(--line-soft);
  background:
    linear-gradient(95deg, rgba(229, 242, 235, 0.86), rgba(252, 249, 242, 0.7));
}

.paper-brand {
  display: flex;
  align-items: center;
  gap: 8px;
}

.paper-brand-mark {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: linear-gradient(145deg, #117564, #0a574a);
  color: #fffdf8;
}

.paper-brand span:not(.paper-brand-mark) {
  display: block;
  color: var(--accent-strong);
  font-size: 8px;
  font-weight: 750;
  letter-spacing: 0.12em;
}

.paper-brand strong {
  display: block;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 750;
}

.paper-stamp {
  flex: 0 0 auto;
  padding: 4px 8px;
  border: 1px solid rgba(172, 112, 55, 0.3);
  border-radius: 6px;
  color: #94622d;
  font-family: var(--font-serif);
  font-size: 10px;
  font-weight: 700;
  transform: rotate(-1.5deg);
}

.paper-patient-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--line-soft);
  background: #fffefa;
  color: var(--muted-strong);
  font-size: 10.5px;
}

.paper-patient-line strong {
  color: var(--ink);
  font-size: 12px;
  font-weight: 750;
}

.paper-allergy {
  padding: 2px 7px;
  border-radius: 999px;
  background: #fcf0ea;
  color: #a44831;
  font-weight: 650;
}

.review-content {
  max-height: 330px;
  padding: 18px 21px 20px;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: #c3d4cc transparent;
}

.paper-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 5px 14px;
  padding: 9px 18px;
  border-top: 1px dashed var(--line);
  background: #fafcf8;
  color: var(--muted);
  font-size: 9.5px;
}

.btn-confirm {
  background: linear-gradient(145deg, #0e6f5e, #084f44);
  color: #fdfbf5;
  box-shadow: 0 8px 18px rgba(11, 95, 81, 0.2);
}

.btn-confirm:hover:not(:disabled) {
  background: linear-gradient(145deg, #0c7764, #08594c);
}

@media (max-width: 640px) {
  .confirm-header {
    padding: 18px;
  }

  .step-bar {
    padding: 11px 18px;
  }

  .step-copy small {
    display: none;
  }

  .confirm-body {
    padding: 16px 18px 20px;
  }

  .identity-grid,
  .delivery-options,
  .review-summary {
    grid-template-columns: 1fr;
  }

  .editor-head {
    align-items: stretch;
    flex-direction: column;
  }

  .advice-mode-tabs {
    align-self: stretch;
  }

  .advice-mode-button {
    flex: 1;
  }

  .summary-delivery-note {
    display: none;
  }

  .confirm-actions {
    align-items: stretch;
    flex-direction: column-reverse;
  }

  .confirm-actions .btn {
    justify-content: center;
    width: 100%;
  }

  .paper-masthead {
    align-items: flex-start;
    flex-direction: column;
  }

  .review-content {
    padding: 16px;
  }
}
</style>
