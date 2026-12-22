<script setup lang="ts">
import {
  Bell,
  CircleAlert,
  CircleCheck,
  Inbox,
  Mail,
  ShieldCheck,
} from '@lucide/vue'
import { computed } from 'vue'

import type { ConfirmDiagnosisResponse, NotificationOutcome, Patient } from '../types'
import { formatPatientLabel } from '../utils/format'

const props = defineProps<{
  response: ConfirmDiagnosisResponse
  patient?: Patient | null
}>()

const emit = defineEmits<{
  openInbox: []
}>()

const outcomes = computed<NotificationOutcome[]>(() => props.response.notifications ?? [])
const patientLabel = computed(
  () => formatPatientLabel(props.patient ?? props.response.patient) || props.response.patient_id || '患者',
)
const hasInAppDelivery = computed(() =>
  outcomes.value.some((item) => item.channel === 'in_app' && item.status === 'sent'),
)

function channelLabel(item: NotificationOutcome): string {
  return item.channel === 'email' ? '邮箱通知' : '系统内消息'
}

function outcomeTitle(item: NotificationOutcome): string {
  if (item.status === 'sent') {
    return item.channel === 'email' ? '审核信息已发送到邮箱' : '站内消息已送达'
  }
  if (item.status === 'not_configured') return '邮件服务未配置，邮件未发送'
  if (item.status === 'unavailable') return '未登记邮箱，邮件未发送'
  if (item.status === 'failed') return '通知发送失败'
  return item.channel === 'email' ? '未选择邮箱通知' : '未选择站内消息通知'
}

function outcomeTone(item: NotificationOutcome): 'success' | 'warning' | 'error' | 'muted' {
  if (item.status === 'sent') return 'success'
  if (item.status === 'failed') return 'error'
  if (item.status === 'not_configured' || item.status === 'unavailable') return 'warning'
  return 'muted'
}
</script>

<template>
  <section class="completion-card" aria-labelledby="completion-title">
    <header class="completion-header">
      <div class="completion-title-group">
        <span class="completion-icon" aria-hidden="true"><CircleCheck :size="23" /></span>
        <div>
          <span class="eyebrow">REVIEW COMPLETED · 任务闭环</span>
          <h2 id="completion-title">审核任务已完成</h2>
        </div>
      </div>
      <span class="record-badge">
        <ShieldCheck :size="14" aria-hidden="true" />
        已写入病历
        <span v-if="response.writer_result?.record_id" class="mono">
          #{{ response.writer_result.record_id }}
        </span>
      </span>
    </header>

    <p class="completion-lead">
      已为 <strong>{{ patientLabel }}</strong> 写入审核后的诊断建议，
      确认医生：<strong>{{ response.reviewer || response.doctor?.name || '医生' }}</strong>。
      <span v-if="response.completed_at">完成时间：{{ response.completed_at }}。</span>
    </p>

    <div class="delivery-grid">
      <article
        v-for="item in outcomes"
        :key="item.channel"
        class="delivery-item"
        :class="`is-${outcomeTone(item)}`"
      >
        <span class="delivery-channel-icon" aria-hidden="true">
          <Mail v-if="item.channel === 'email'" :size="18" />
          <Bell v-else :size="18" />
        </span>
        <div class="delivery-copy">
          <span class="delivery-channel">{{ channelLabel(item) }}</span>
          <strong>
            <CircleCheck v-if="item.status === 'sent'" :size="14" aria-hidden="true" />
            <CircleAlert v-else-if="outcomeTone(item) === 'error' || outcomeTone(item) === 'warning'" :size="14" aria-hidden="true" />
            {{ outcomeTitle(item) }}
          </strong>
          <p>{{ item.message }}</p>
        </div>
      </article>
    </div>

    <footer class="completion-footer">
      <span>
        <ShieldCheck :size="13" aria-hidden="true" />
        病历写入与通知状态均已记录到本次审核任务
      </span>
      <button
        v-if="hasInAppDelivery"
        type="button"
        class="completion-link"
        @click="emit('openInbox')"
      >
        <Inbox :size="14" aria-hidden="true" />
        查看站内消息
      </button>
    </footer>
  </section>
</template>

<style scoped>
.completion-card {
  padding: 20px 22px 17px;
  border: 1px solid rgba(31, 127, 103, 0.18);
  border-radius: var(--radius-lg);
  background:
    radial-gradient(circle at 100% 0%, rgba(215, 238, 226, 0.86), transparent 46%),
    linear-gradient(135deg, #fbfefb, #fffdf8);
  box-shadow: 0 14px 32px rgba(21, 75, 62, 0.08);
}

.completion-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.completion-title-group {
  display: flex;
  align-items: center;
  gap: 11px;
}

.completion-icon {
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: linear-gradient(145deg, #168068, #0c5c4d);
  color: #fffdf8;
  box-shadow: 0 8px 18px rgba(11, 95, 81, 0.2);
}

.completion-title-group h2 {
  margin: 2px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 750;
  line-height: 1.35;
}

.record-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 10px;
  border: 1px solid rgba(16, 114, 94, 0.14);
  border-radius: 999px;
  background: rgba(255, 255, 252, 0.74);
  color: #216b5b;
  font-size: 11px;
  font-weight: 650;
}

.completion-lead {
  margin: 13px 0 0;
  color: var(--muted-strong);
  font-size: 12.5px;
  line-height: 1.75;
}

.completion-lead strong {
  color: var(--ink);
  font-weight: 750;
}

.delivery-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 15px;
}

.delivery-item {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 12px;
  border: 1px solid var(--line-soft);
  border-radius: 13px;
  background: rgba(255, 255, 252, 0.74);
}

.delivery-channel-icon {
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: var(--brand-wash);
  color: var(--brand);
}

.delivery-copy {
  min-width: 0;
  flex: 1;
}

.delivery-channel {
  display: block;
  color: var(--muted);
  font-size: 9.5px;
  font-weight: 600;
  letter-spacing: 0.05em;
}

.delivery-copy strong {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 750;
  line-height: 1.5;
}

.delivery-copy strong :deep(svg) {
  flex: 0 0 auto;
}

.delivery-copy p {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.delivery-item.is-success .delivery-channel-icon {
  background: #e3f3eb;
  color: #1a7d66;
}

.delivery-item.is-success .delivery-copy strong {
  color: #246d5d;
}

.delivery-item.is-warning {
  border-color: rgba(183, 126, 54, 0.17);
  background: #fffaf1;
}

.delivery-item.is-warning .delivery-channel-icon {
  background: #fbf0dd;
  color: #a07334;
}

.delivery-item.is-warning .delivery-copy strong {
  color: #8a5b24;
}

.delivery-item.is-error {
  border-color: rgba(191, 85, 67, 0.2);
  background: #fff6f2;
}

.delivery-item.is-error .delivery-channel-icon {
  background: #fbe9e2;
  color: #b04e3c;
}

.delivery-item.is-error .delivery-copy strong {
  color: #9c4030;
}

.delivery-item.is-muted .delivery-channel-icon {
  background: #f0f2ed;
  color: #7c8d86;
}

.completion-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--line);
  color: var(--muted);
  font-size: 10.5px;
}

.completion-footer > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  line-height: 1.5;
}

.completion-footer > span :deep(svg) {
  flex: 0 0 auto;
  color: var(--brand);
}

.completion-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 4px;
  border: 0;
  background: none;
  color: var(--brand);
  font: inherit;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.completion-link:hover {
  color: var(--brand-strong);
  text-decoration: underline;
  text-underline-offset: 3px;
}

@media (max-width: 640px) {
  .completion-card {
    padding: 17px;
  }

  .delivery-grid {
    grid-template-columns: 1fr;
  }
}
</style>
