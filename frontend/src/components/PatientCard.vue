<script setup lang="ts">
import {
  ArrowUpRight,
  BedDouble,
  Building2,
  Pill,
  ShieldAlert,
  ShieldCheck,
  Stethoscope,
} from '@lucide/vue'
import { computed } from 'vue'

import type { Patient } from '../types'

const props = defineProps<{
  patient: Patient
}>()

defineEmits<{
  select: [patient: Patient]
}>()

const hasAllergy = computed(() => {
  const allergy = props.patient.allergy?.trim()
  return Boolean(allergy && !['无', '暂无', '无过敏史', '-'].includes(allergy))
})

const safeValue = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || String(value).trim() === '') return '—'
  return String(value)
}
</script>

<template>
  <article class="patient-card">
    <div class="patient-card-top">
      <div class="patient-identity">
        <span class="patient-avatar" aria-hidden="true">{{ patient.name?.slice(0, 1) || '患' }}</span>
        <div>
          <div class="patient-title-row">
            <h3>{{ patient.name || '未命名患者' }}</h3>
            <span class="patient-demographics">
              {{ safeValue(patient.gender) }} · {{ safeValue(patient.age) }} 岁
            </span>
          </div>
          <div class="patient-id-row">
            <span class="mono">患者 ID {{ patient.patient_id }}</span>
            <span class="dot-separator" aria-hidden="true"></span>
            <span class="mono">住院号 {{ safeValue(patient.inpatient_no) }}</span>
          </div>
        </div>
      </div>

      <span class="allergy-tag" :class="hasAllergy ? 'is-alert' : 'is-clear'">
        <ShieldAlert v-if="hasAllergy" :size="14" aria-hidden="true" />
        <ShieldCheck v-else :size="14" aria-hidden="true" />
        {{ hasAllergy ? `过敏：${patient.allergy}` : safeValue(patient.allergy) }}
      </span>
    </div>

    <div class="patient-meta-grid">
      <div class="meta-item">
        <span class="meta-icon"><Building2 :size="15" aria-hidden="true" /></span>
        <div>
          <span class="meta-label">所在科室</span>
          <span class="meta-value">{{ safeValue(patient.department) }}</span>
        </div>
      </div>
      <div class="meta-item">
        <span class="meta-icon"><BedDouble :size="15" aria-hidden="true" /></span>
        <div>
          <span class="meta-label">床位</span>
          <span class="meta-value">{{ safeValue(patient.bed_no) }}</span>
        </div>
      </div>
      <div class="meta-item">
        <span class="meta-icon"><Stethoscope :size="15" aria-hidden="true" /></span>
        <div>
          <span class="meta-label">主要诊断</span>
          <span class="meta-value">{{ safeValue(patient.diagnosis) }}</span>
        </div>
      </div>
      <div class="meta-item">
        <span class="meta-icon"><Pill :size="15" aria-hidden="true" /></span>
        <div>
          <span class="meta-label">当前用药</span>
          <span class="meta-value">{{ safeValue(patient.medication) }}</span>
        </div>
      </div>
    </div>

    <div class="chief-complaint">
      <span>主诉 / 本次原因</span>
      <p>{{ safeValue(patient.chief_complaint) }}</p>
    </div>

    <div class="patient-card-footer">
      <span class="patient-card-caption">选择后将带入患者信息并生成问诊问题</span>
      <button type="button" class="btn btn-primary btn-small" @click="$emit('select', patient)">
        选择并开始问诊
        <ArrowUpRight :size="16" aria-hidden="true" />
      </button>
    </div>
  </article>
</template>

<style scoped>
.patient-card {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 22px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--paper);
  box-shadow: var(--shadow-sm);
  transition:
    transform 180ms ease,
    border-color 180ms ease,
    box-shadow 180ms ease;
}

.patient-card:hover {
  transform: translateY(-2px);
  border-color: rgba(14, 111, 96, 0.26);
  box-shadow: var(--shadow-md);
}

.patient-card-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.patient-identity {
  display: flex;
  align-items: center;
  gap: 13px;
  min-width: 0;
}

.patient-avatar {
  width: 46px;
  height: 46px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid rgba(14, 111, 96, 0.14);
  border-radius: 15px;
  background:
    linear-gradient(145deg, rgba(226, 241, 235, 0.95), rgba(248, 244, 235, 0.9));
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 700;
}

.patient-title-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}

.patient-title-row h3 {
  margin: 0;
  color: var(--ink);
  font-size: 18px;
  font-weight: 760;
  letter-spacing: 0.02em;
}

.patient-demographics {
  color: var(--muted);
  font-size: 13px;
}

.patient-id-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 5px;
  color: var(--muted);
  font-size: 11.5px;
}

.dot-separator {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: #a3b3ad;
}

.allergy-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: 0 0 auto;
  max-width: 190px;
  padding: 6px 10px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 650;
  line-height: 1.25;
}

.allergy-tag.is-alert {
  border-color: rgba(190, 85, 61, 0.2);
  background: #fcf0ea;
  color: #a44831;
}

.allergy-tag.is-clear {
  border-color: rgba(44, 133, 110, 0.16);
  background: #edf6f2;
  color: #266f5f;
}

.patient-meta-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1px;
  overflow: hidden;
  border: 1px solid var(--line-soft);
  border-radius: 13px;
  background: var(--line-soft);
}

.meta-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
  padding: 12px 13px;
  background: #fbfcf9;
}

.meta-icon {
  width: 27px;
  height: 27px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--brand-wash);
  color: var(--brand);
}

.meta-item > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.meta-label {
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.04em;
}

.meta-value {
  color: var(--ink-soft);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.chief-complaint {
  position: relative;
  padding: 13px 15px 13px 17px;
  border-radius: 0 12px 12px 0;
  background: linear-gradient(90deg, rgba(226, 240, 234, 0.68), rgba(248, 245, 237, 0.4));
}

.chief-complaint::before {
  content: '';
  position: absolute;
  top: 12px;
  bottom: 12px;
  left: 0;
  width: 3px;
  border-radius: 3px;
  background: var(--brand);
}

.chief-complaint span {
  color: var(--brand-strong);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.chief-complaint p {
  margin: 4px 0 0;
  color: var(--ink-soft);
  font-size: 13.5px;
  line-height: 1.65;
}

.patient-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 2px;
}

.patient-card-caption {
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.5;
}

@media (max-width: 560px) {
  .patient-card {
    padding: 18px;
  }

  .patient-card-top {
    flex-direction: column;
  }

  .patient-meta-grid {
    grid-template-columns: 1fr;
  }

  .patient-card-footer {
    align-items: stretch;
    flex-direction: column;
  }

  .patient-card-footer .btn {
    justify-content: center;
  }
}

@media (max-width: 960px) and (min-width: 561px) {
  .patient-meta-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
