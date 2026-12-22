<script setup lang="ts">
import { Bell, ChevronDown, Mail, Stethoscope } from '@lucide/vue'
import { computed } from 'vue'

import type { DoctorProfile } from '../types'

const props = withDefaults(
  defineProps<{
    doctors: DoctorProfile[]
    doctorId: string
    unreadCount?: number
    totalCount?: number
    loading?: boolean
  }>(),
  {
    unreadCount: 0,
    totalCount: 0,
    loading: false,
  },
)

const emit = defineEmits<{
  'update:doctorId': [value: string]
  openInbox: []
}>()

const doctor = computed(() => props.doctors.find((item) => item.id === props.doctorId) ?? null)
const readCount = computed(() => Math.max(0, props.totalCount - props.unreadCount))

function onSelect(event: Event) {
  emit('update:doctorId', (event.target as HTMLSelectElement).value)
}
</script>

<template>
  <section class="doctor-bar" :class="{ 'is-empty': !doctor }" aria-label="当前医生">
    <div class="doctor-current">
      <span class="doctor-mark" aria-hidden="true"><Stethoscope :size="20" /></span>
      <div class="doctor-copy">
        <span class="doctor-caption">CURRENT CLINICIAN · 当前医生</span>
        <template v-if="doctor">
          <div class="doctor-name-line">
            <strong>{{ doctor.name }}</strong>
            <span>{{ doctor.department || '未填写科室' }} · {{ doctor.title || '医生' }}</span>
          </div>
          <p :class="{ 'is-missing': !doctor.email }">
            <Mail :size="12" aria-hidden="true" />
            {{ doctor.email ? `审核通知邮箱：${doctor.email}` : '未登记邮箱，将无法使用邮件通知' }}
          </p>
        </template>
        <template v-else>
          <div class="doctor-name-line">
            <strong>尚未选择当前医生</strong>
          </div>
          <p>请先选择医生身份，再选择患者发起审核任务。</p>
        </template>
      </div>
    </div>

    <div class="doctor-actions">
      <label class="doctor-select-wrap">
        <span class="sr-only">切换当前医生</span>
        <select
          id="doctor-select"
          :value="doctorId"
          :disabled="loading"
          aria-label="当前医生"
          @change="onSelect"
        >
          <option value="">{{ loading ? '正在加载医生目录…' : '选择当前医生' }}</option>
          <option v-for="item in doctors" :key="item.id" :value="item.id">
            {{ item.name }} · {{ item.title || '医生' }}
          </option>
        </select>
        <ChevronDown :size="15" aria-hidden="true" />
      </label>

      <button
        type="button"
        class="inbox-button"
        :disabled="!doctor"
        :aria-label="`打开站内消息：共 ${totalCount} 条，未查阅 ${unreadCount} 条，已查阅 ${readCount} 条`"
        :title="`共 ${totalCount} 条 · 未查阅 ${unreadCount} 条 · 已查阅 ${readCount} 条`"
        @click="emit('openInbox')"
      >
        <span class="inbox-bell" aria-hidden="true">
          <Bell :size="16" />
          <span v-if="unreadCount > 0" class="inbox-unread-dot">
            {{ unreadCount > 9 ? '9+' : unreadCount }}
          </span>
        </span>
        <span>站内消息</span>
        <span class="inbox-count" :class="{ 'has-unread': unreadCount > 0 }">
          {{ totalCount > 99 ? '99+' : totalCount }}
        </span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.doctor-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 28px;
  padding: 13px 16px;
  border: 1px solid rgba(23, 72, 61, 0.1);
  border-radius: 17px;
  background:
    linear-gradient(100deg, rgba(255, 255, 252, 0.86), rgba(247, 250, 244, 0.7));
  box-shadow: 0 8px 24px rgba(20, 61, 52, 0.045);
  backdrop-filter: blur(10px);
}

.doctor-bar.is-empty {
  border-style: dashed;
  border-color: rgba(180, 119, 66, 0.34);
  background: linear-gradient(100deg, rgba(253, 247, 239, 0.9), rgba(255, 254, 250, 0.8));
}

.doctor-current {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.doctor-mark {
  width: 39px;
  height: 39px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid rgba(13, 107, 91, 0.11);
  border-radius: 12px;
  background: linear-gradient(145deg, #e7f3ed, #faf5ea);
  color: var(--brand);
}

.is-empty .doctor-mark {
  border-color: rgba(179, 117, 63, 0.14);
  background: linear-gradient(145deg, #fbeee2, #faf5ea);
  color: var(--accent-strong);
}

.doctor-copy {
  min-width: 0;
}

.doctor-caption {
  display: block;
  color: var(--accent-strong);
  font-size: 8.5px;
  font-weight: 750;
  letter-spacing: 0.14em;
  line-height: 1.5;
}

.doctor-name-line {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 9px;
}

.doctor-name-line strong {
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 750;
}

.doctor-name-line span {
  color: var(--muted-strong);
  font-size: 11.5px;
}

.doctor-copy p {
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.5;
}

.doctor-copy p.is-missing {
  color: #986630;
}

.doctor-actions {
  display: flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 8px;
}

.doctor-select-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.doctor-select-wrap select {
  appearance: none;
  min-width: 166px;
  height: 36px;
  padding: 0 31px 0 12px;
  border: 1px solid #cedcd5;
  border-radius: 10px;
  outline: none;
  background: #fffefa;
  color: var(--ink-soft);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease;
}

.doctor-select-wrap select:focus {
  border-color: rgba(13, 107, 91, 0.65);
  box-shadow: 0 0 0 4px rgba(13, 107, 91, 0.09);
}

.doctor-select-wrap select:disabled {
  opacity: 0.55;
  cursor: wait;
}

.doctor-select-wrap > svg {
  position: absolute;
  right: 10px;
  color: var(--muted);
  pointer-events: none;
}

.inbox-button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fffefa;
  color: var(--muted-strong);
  font: inherit;
  font-size: 11.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    border-color 150ms ease,
    background 150ms ease,
    color 150ms ease;
}

.inbox-button:hover:not(:disabled) {
  border-color: rgba(13, 107, 91, 0.25);
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.inbox-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.inbox-bell {
  position: relative;
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
}

.inbox-unread-dot {
  position: absolute;
  top: -9px;
  right: -11px;
  min-width: 16px;
  height: 16px;
  display: inline-grid;
  place-items: center;
  padding: 0 3px;
  border-radius: 999px;
  background: var(--accent);
  color: #fffdf8;
  font-size: 8.5px;
  font-weight: 750;
  line-height: 1;
  box-shadow: 0 0 0 2px #fffefa;
}

.inbox-count {
  min-width: 21px;
  height: 20px;
  display: inline-grid;
  place-items: center;
  padding: 0 5px;
  border-radius: 999px;
  background: #eef2ec;
  color: var(--muted);
  font-size: 10px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.inbox-count.has-unread {
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

@media (max-width: 760px) {
  .doctor-bar {
    align-items: stretch;
    flex-direction: column;
    gap: 12px;
    margin-bottom: 22px;
    padding: 13px;
  }

  .doctor-actions {
    width: 100%;
  }

  .doctor-select-wrap {
    flex: 1;
  }

  .doctor-select-wrap select {
    width: 100%;
  }
}
</style>
