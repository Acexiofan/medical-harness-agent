<script setup lang="ts">
import {
  ArrowRight,
  ClipboardCheck,
  FileText,
  Mail,
  ShieldCheck,
  Stethoscope,
  X,
} from '@lucide/vue'
import { computed } from 'vue'

import type { DoctorProfile, Patient, ReviewIntent } from '../types'
import { formatPatientLabel } from '../utils/format'
import AppModal from './AppModal.vue'

const props = defineProps<{
  open: boolean
  patient: Patient | null
  doctor: DoctorProfile | null
}>()

const emit = defineEmits<{
  close: []
  confirm: [intent: ReviewIntent]
}>()

const hasAllergy = computed(() => {
  const allergy = props.patient?.allergy?.trim()
  return Boolean(allergy && !['无', '暂无', '无过敏史', '-'].includes(allergy))
})
const patientLabel = computed(() => formatPatientLabel(props.patient))
</script>

<template>
  <AppModal :open="open" labelled-by="ehr-intent-title" @close="emit('close')">
    <div class="intent-modal">
      <header class="intent-header">
        <div class="intent-title-group">
          <span class="intent-icon" aria-hidden="true"><ClipboardCheck :size="22" /></span>
          <div>
            <span class="eyebrow">TASK ORCHESTRATION · 审核意图</span>
            <h2 id="ehr-intent-title">是否审核并写入电子病历？</h2>
          </div>
        </div>
        <button
          type="button"
          class="modal-close"
          aria-label="暂不发起审核任务"
          @click="emit('close')"
        >
          <X :size="20" aria-hidden="true" />
        </button>
      </header>

      <div class="intent-body">
        <p class="intent-lead">
          已选择患者档案。请先确认当前医生与任务目标，系统将据此编排后续步骤。
        </p>

        <div class="intent-context">
          <div v-if="patient" class="context-card">
            <span class="context-avatar" aria-hidden="true">{{ patient.name?.slice(0, 1) }}</span>
            <div class="context-copy">
              <span class="context-label">已选患者</span>
              <strong>{{ patient.name }} <small>{{ patient.gender }} · {{ patient.age }} 岁</small></strong>
              <p class="mono">{{ patient.patient_id }} · {{ patient.department || '未填写科室' }} · {{ patient.bed_no || '未填写床位' }}</p>
              <span class="allergy-chip" :class="hasAllergy ? 'is-alert' : 'is-clear'">
                {{ hasAllergy ? `过敏：${patient.allergy}` : '无已知过敏' }}
              </span>
            </div>
          </div>

          <div v-if="doctor" class="context-card is-doctor">
            <span class="context-avatar is-doctor" aria-hidden="true"><Stethoscope :size="21" /></span>
            <div class="context-copy">
              <span class="context-label">当前医生</span>
              <strong>{{ doctor.name }} <small>{{ doctor.title || '医生' }}</small></strong>
              <p>{{ doctor.department || '未填写科室' }}</p>
              <span class="email-chip" :class="{ 'is-missing': !doctor.email }">
                <Mail :size="12" aria-hidden="true" />
                {{ doctor.email || '未登记邮箱' }}
              </span>
            </div>
          </div>
        </div>

        <div class="intent-question">
          <span class="question-mark" aria-hidden="true">?</span>
          <div>
            <strong>
              {{ doctor?.name || '当前医生' }}，是否由您审核
              <span class="question-patient">{{ patientLabel }}</span>
              的诊断建议并写入电子病历？
            </strong>
            <p>
              系统会先生成有证据的诊断草案。只有证据充分、评估通过且您再次确认后才会写入病历；
              审核完成后，将根据您的选择发送邮箱或站内通知。
            </p>
          </div>
        </div>

        <div class="intent-options">
          <button type="button" class="intent-option is-primary" @click="emit('confirm', 'review')">
            <span class="option-icon" aria-hidden="true"><ClipboardCheck :size="21" /></span>
            <span class="option-copy">
              <strong>是，进入审核并写入病历流程</strong>
              <small>生成草案 → 自动打开人工审核 → 写入后按选择通知</small>
            </span>
            <ArrowRight class="option-arrow" :size="18" aria-hidden="true" />
          </button>
          <button type="button" class="intent-option is-secondary" @click="emit('confirm', 'draft')">
            <span class="option-icon" aria-hidden="true"><FileText :size="20" /></span>
            <span class="option-copy">
              <strong>仅生成参考草案，不入病历</strong>
              <small>只查阅带证据边界的建议，不进入人工审核与通知</small>
            </span>
            <ArrowRight class="option-arrow" :size="18" aria-hidden="true" />
          </button>
        </div>

        <div class="intent-safety">
          <ShieldCheck :size="15" aria-hidden="true" />
          <p>
            如果患者档案无法核验、知识库没有直接相关依据，或安全评估未通过，系统会直接阻断任务，
            不会生成可写入病历的具体诊断或用药建议。
          </p>
        </div>
      </div>
    </div>
  </AppModal>
</template>

<style scoped>
.intent-modal {
  display: flex;
  flex-direction: column;
  max-height: min(92vh, 920px);
}

.intent-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 22px 24px 18px;
  border-bottom: 1px solid var(--line-soft);
  background:
    radial-gradient(circle at 100% 0%, rgba(223, 238, 230, 0.82), transparent 48%),
    #fdfefb;
}

.intent-title-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.intent-icon {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: linear-gradient(145deg, #117564, #0a574a);
  color: #f8f4e9;
  box-shadow: 0 8px 18px rgba(11, 95, 81, 0.18);
}

.intent-title-group h2 {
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

.modal-close:hover {
  background: #fff;
  color: var(--ink);
}

.intent-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 24px 24px;
  overflow-y: auto;
  background: #fffefa;
}

.intent-lead {
  margin: 0;
  color: var(--muted-strong);
  font-size: 12.5px;
  line-height: 1.7;
}

.intent-context {
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: 12px;
}

.context-card {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 14px;
  border: 1px solid var(--line-soft);
  border-radius: 14px;
  background: #fafcf8;
}

.context-card.is-doctor {
  background: linear-gradient(145deg, #f7faf5, #fcf8f0);
}

.context-avatar {
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 12px;
  background: linear-gradient(145deg, #e3f1eb, #fbf6ec);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 19px;
  font-weight: 700;
}

.context-avatar.is-doctor {
  color: var(--brand);
}

.context-copy {
  min-width: 0;
  flex: 1;
}

.context-label {
  display: block;
  margin-bottom: 2px;
  color: var(--muted);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.06em;
}

.context-copy strong {
  color: var(--ink);
  font-size: 14px;
  font-weight: 750;
}

.context-copy strong small {
  color: var(--muted);
  font-size: 11px;
  font-weight: 500;
}

.context-copy p {
  margin: 4px 0 8px;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.allergy-chip,
.email-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 7px;
  border-radius: 999px;
  background: #edf6f2;
  color: #296f60;
  font-size: 10.5px;
  font-weight: 650;
  line-height: 1.4;
}

.allergy-chip.is-alert {
  background: #fcf0ea;
  color: #a44831;
}

.email-chip {
  max-width: 100%;
  background: #f0f5ef;
  color: #41675d;
  overflow-wrap: anywhere;
}

.email-chip.is-missing {
  background: #fbf1e5;
  color: #8d632d;
}

.intent-question {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 15px 16px;
  border: 1px solid rgba(13, 107, 91, 0.13);
  border-radius: 14px;
  background: linear-gradient(110deg, rgba(231, 243, 236, 0.85), rgba(252, 249, 241, 0.8));
}

.question-mark {
  width: 27px;
  height: 27px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fffefa;
  color: var(--accent-strong);
  font-family: var(--font-serif);
  font-size: 17px;
  font-weight: 750;
  box-shadow: 0 3px 10px rgba(24, 67, 57, 0.06);
}

.intent-question strong {
  display: block;
  color: var(--ink);
  font-size: 14px;
  font-weight: 750;
  line-height: 1.55;
}

.question-patient {
  color: var(--brand-strong);
  font-weight: 800;
}

.intent-question p {
  margin: 5px 0 0;
  color: var(--muted-strong);
  font-size: 11.5px;
  line-height: 1.7;
}

.intent-options {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}

.intent-option {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 13px 14px;
  border: 1px solid transparent;
  border-radius: 14px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    transform 150ms ease,
    box-shadow 150ms ease,
    border-color 150ms ease;
}

.intent-option:hover {
  transform: translateY(-1px);
}

.intent-option.is-primary {
  background: linear-gradient(135deg, #0f7463, #0a5448);
  color: #fffdf8;
  box-shadow: 0 10px 22px rgba(11, 92, 78, 0.2);
}

.intent-option.is-secondary {
  border-color: var(--line);
  background: #fffefa;
  color: var(--ink-soft);
}

.intent-option.is-secondary:hover {
  border-color: rgba(13, 107, 91, 0.25);
  background: var(--brand-wash);
}

.option-icon {
  width: 38px;
  height: 38px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: rgba(255, 255, 252, 0.16);
}

.is-secondary .option-icon {
  background: var(--brand-wash);
  color: var(--brand);
}

.option-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.option-copy strong {
  font-size: 13px;
  font-weight: 700;
}

.option-copy small {
  font-size: 10.5px;
  line-height: 1.5;
  opacity: 0.78;
}

.option-arrow {
  flex: 0 0 auto;
  opacity: 0.75;
}

.intent-safety {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding: 2px 2px 0;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.65;
}

.intent-safety :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--brand);
}

.intent-safety p {
  margin: 0;
}

@media (max-width: 640px) {
  .intent-header {
    padding: 18px;
  }

  .intent-body {
    padding: 16px 18px 20px;
  }

  .intent-context {
    grid-template-columns: 1fr;
  }
}
</style>
