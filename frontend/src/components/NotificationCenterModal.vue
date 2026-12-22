<script setup lang="ts">
import {
  BellRing,
  Check,
  CheckCheck,
  CircleAlert,
  CircleCheck,
  Clock3,
  Inbox,
  LoaderCircle,
  RefreshCw,
  X,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import {
  getDoctorNotifications,
  getErrorMessage,
  markDoctorNotificationRead,
  markDoctorNotificationsRead,
} from '../api/client'
import type { DoctorProfile, InAppNotification } from '../types'
import { renderMarkdown } from '../utils/markdown'
import AppModal from './AppModal.vue'
import PaginationBar from './PaginationBar.vue'

type InboxFilter = 'all' | 'unread' | 'read'

const props = defineProps<{
  open: boolean
  doctor: DoctorProfile | null
}>()

const emit = defineEmits<{
  close: []
  changed: []
}>()

const loading = ref(false)
const markingAll = ref(false)
const actionLoadingId = ref<number | null>(null)
const error = ref('')
const activeFilter = ref<InboxFilter>('all')
const notifications = ref<InAppNotification[]>([])
const totalCount = ref(0)
const unreadCount = ref(0)
const readCount = ref(0)
const filteredCount = ref(0)
const page = ref(1)
const pageSize = 6
const totalPages = ref(1)

const tabs = computed(() => [
  { key: 'all' as const, label: '全部', count: totalCount.value },
  { key: 'unread' as const, label: '未查阅', count: unreadCount.value },
  { key: 'read' as const, label: '已查阅', count: readCount.value },
])

const emptyCopy = computed(() => {
  if (activeFilter.value === 'unread') {
    return { title: '没有未查阅的消息', description: '所有站内审核通知都已查阅。' }
  }
  if (activeFilter.value === 'read') {
    return { title: '还没有已查阅的消息', description: '查阅并标记后，审核通知会归档到这里。' }
  }
  return {
    title: '暂时没有站内消息',
    description: '当您选择“发送到系统内消息通知”并完成审核写入后，审核信息会出现在这里。',
  }
})

async function loadInbox(silent = false) {
  if (!props.doctor || (loading.value && !silent)) return
  loading.value = true
  error.value = ''
  try {
    const response = await getDoctorNotifications(props.doctor.id, {
      status: activeFilter.value,
      page: page.value,
      pageSize,
    })
    notifications.value = response.notifications
    totalCount.value = response.total_count
    unreadCount.value = response.unread_count
    readCount.value = response.read_count
    filteredCount.value = response.filtered_count
    page.value = response.page
    totalPages.value = response.total_pages
  } catch (requestError) {
    error.value = getErrorMessage(requestError, '站内消息加载失败，请稍后重试。')
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      activeFilter.value = 'all'
      page.value = 1
      void loadInbox()
    }
  },
)

function setFilter(filter: InboxFilter) {
  if (activeFilter.value === filter) return
  activeFilter.value = filter
  page.value = 1
  void loadInbox()
}

function changePage(target: number) {
  if (loading.value) return
  page.value = target
  void loadInbox()
}

async function markOne(item: InAppNotification) {
  if (!props.doctor || item.read_at || actionLoadingId.value !== null) return
  actionLoadingId.value = item.id
  error.value = ''
  try {
    await markDoctorNotificationRead(props.doctor.id, item.id)
    await loadInbox(true)
    emit('changed')
  } catch (requestError) {
    error.value = getErrorMessage(requestError, '标记已查阅失败，请稍后重试。')
  } finally {
    actionLoadingId.value = null
  }
}

async function markAll() {
  if (!props.doctor || unreadCount.value === 0 || markingAll.value) return
  markingAll.value = true
  error.value = ''
  try {
    await markDoctorNotificationsRead(props.doctor.id)
    await loadInbox(true)
    emit('changed')
  } catch (requestError) {
    error.value = getErrorMessage(requestError, '全部标为已查阅失败，请稍后重试。')
  } finally {
    markingAll.value = false
  }
}

function renderBody(body: string | null): string {
  return renderMarkdown(body || '')
}
</script>

<template>
  <AppModal :open="open" labelled-by="notification-center-title" @close="emit('close')">
    <div class="inbox-modal">
      <header class="inbox-header">
        <div class="inbox-title-group">
          <span class="inbox-icon" aria-hidden="true"><BellRing :size="22" /></span>
          <div>
            <span class="eyebrow">IN-APP NOTIFICATIONS</span>
            <h2 id="notification-center-title">站内消息</h2>
            <p v-if="doctor">{{ doctor.name }} 的审核通知收件箱 · 共 {{ totalCount }} 条</p>
          </div>
        </div>
        <div class="inbox-header-actions">
          <button
            type="button"
            class="inbox-refresh"
            :disabled="loading"
            aria-label="刷新站内消息"
            @click="loadInbox()"
          >
            <LoaderCircle v-if="loading" class="spin" :size="16" />
            <RefreshCw v-else :size="16" />
          </button>
          <button
            type="button"
            class="modal-close"
            aria-label="关闭站内消息"
            @click="emit('close')"
          >
            <X :size="20" aria-hidden="true" />
          </button>
        </div>
      </header>

      <div class="inbox-body">
        <div v-if="error" class="inbox-state is-error" role="alert">
          <span class="state-icon"><CircleAlert :size="23" /></span>
          <div>
            <strong>消息操作未能完成</strong>
            <p>{{ error }}</p>
          </div>
          <button type="button" class="btn btn-outline btn-small" @click="loadInbox()">重试</button>
        </div>

        <div v-else-if="loading && notifications.length === 0" class="inbox-loading" aria-label="正在加载站内消息">
          <LoaderCircle class="spin" :size="24" />
          <span>正在读取审核通知…</span>
        </div>

        <template v-else>
          <div class="inbox-overview">
            <div class="inbox-stats" aria-label="站内消息统计">
              <span><strong>{{ totalCount }}</strong>全部</span>
              <span class="is-unread"><i aria-hidden="true"></i><strong>{{ unreadCount }}</strong>未查阅</span>
              <span class="is-read"><CircleCheck :size="12" aria-hidden="true" /><strong>{{ readCount }}</strong>已查阅</span>
            </div>
            <button
              type="button"
              class="mark-all-button"
              :disabled="unreadCount === 0 || markingAll || loading"
              @click="markAll"
            >
              <LoaderCircle v-if="markingAll" class="spin" :size="14" aria-hidden="true" />
              <CheckCheck v-else :size="15" aria-hidden="true" />
              {{ markingAll ? '处理中…' : '全部标为已查阅' }}
            </button>
          </div>

          <div class="inbox-tabs" role="tablist" aria-label="按查阅状态筛选">
            <button
              v-for="tab in tabs"
              :key="tab.key"
              type="button"
              role="tab"
              class="inbox-tab"
              :class="{ 'is-active': activeFilter === tab.key }"
              :aria-selected="activeFilter === tab.key"
              @click="setFilter(tab.key)"
            >
              <span>{{ tab.label }}</span>
              <span class="tab-count">{{ tab.count }}</span>
            </button>
          </div>

          <div v-if="notifications.length === 0" class="inbox-state is-empty">
            <span class="state-icon"><Inbox :size="25" /></span>
            <div>
              <strong>{{ emptyCopy.title }}</strong>
              <p>{{ emptyCopy.description }}</p>
            </div>
          </div>

          <div v-else class="inbox-list">
            <article
              v-for="item in notifications"
              :key="item.id"
              class="inbox-item"
              :class="item.read_at ? 'is-read' : 'is-unread'"
            >
              <header class="inbox-item-header">
                <div>
                  <div class="inbox-item-tags">
                    <span class="inbox-item-tag">审核通知</span>
                    <span class="inbox-status" :class="item.read_at ? 'is-read' : 'is-unread'">
                      <CircleCheck v-if="item.read_at" :size="12" aria-hidden="true" />
                      <i v-else aria-hidden="true"></i>
                      {{ item.read_at ? '已查阅' : '未查阅' }}
                    </span>
                  </div>
                  <h3>{{ item.subject || '诊断建议审核完成' }}</h3>
                </div>
                <span class="inbox-time">
                  <Clock3 :size="12" aria-hidden="true" />
                  {{ item.created_at }}
                </span>
              </header>
              <div class="inbox-message markdown-body" v-html="renderBody(item.body)"></div>
              <footer class="inbox-item-footer">
                <span v-if="item.task_id" class="mono">任务 {{ item.task_id }}</span>
                <span>患者 {{ item.patient_id || '—' }}</span>
                <span class="footer-spacer"></span>
                <button
                  v-if="!item.read_at"
                  type="button"
                  class="mark-read-button"
                  :disabled="actionLoadingId === item.id || markingAll"
                  @click="markOne(item)"
                >
                  <LoaderCircle v-if="actionLoadingId === item.id" class="spin" :size="13" aria-hidden="true" />
                  <Check v-else :size="13" aria-hidden="true" />
                  {{ actionLoadingId === item.id ? '处理中…' : '标为已查阅' }}
                </button>
                <span v-else class="read-done">
                  <CircleCheck :size="13" aria-hidden="true" />
                  已查阅 · {{ item.read_at }}
                </span>
              </footer>
            </article>
          </div>
          <PaginationBar
            v-if="notifications.length > 0"
            :page="page"
            :total-pages="totalPages"
            :total-items="filteredCount"
            unit="条消息"
            :loading="loading"
            @change="changePage"
          />
        </template>
      </div>
    </div>
  </AppModal>
</template>

<style scoped>
.inbox-modal {
  display: flex;
  flex-direction: column;
  max-height: min(92vh, 900px);
}

.inbox-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 22px 24px 18px;
  border-bottom: 1px solid var(--line-soft);
  background:
    radial-gradient(circle at 100% 0%, rgba(222, 239, 231, 0.86), transparent 48%),
    #fdfefb;
}

.inbox-title-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.inbox-icon {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: linear-gradient(145deg, #117564, #0a574a);
  color: #f8f4e9;
  box-shadow: 0 8px 18px rgba(11, 95, 81, 0.18);
}

.inbox-title-group h2 {
  margin: 2px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 750;
  line-height: 1.35;
}

.inbox-title-group p {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 11.5px;
}

.inbox-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.inbox-refresh,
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

.inbox-refresh:hover:not(:disabled),
.modal-close:hover {
  background: #fff;
  color: var(--ink);
}

.inbox-refresh:disabled {
  opacity: 0.5;
  cursor: wait;
}

.inbox-body {
  padding: 18px 24px 24px;
  overflow-y: auto;
  background: #fffefa;
}

.inbox-overview {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.inbox-stats {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}

.inbox-stats > span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 28px;
  padding: 0 9px;
  border: 1px solid var(--line-soft);
  border-radius: 9px;
  background: #f8faf6;
  color: var(--muted-strong);
  font-size: 10.5px;
  font-weight: 600;
}

.inbox-stats strong {
  color: var(--ink);
  font-size: 13px;
  font-weight: 750;
  font-variant-numeric: tabular-nums;
}

.inbox-stats .is-unread {
  border-color: rgba(194, 135, 64, 0.2);
  background: #fcf5e8;
  color: #8a6029;
}

.inbox-stats .is-unread strong {
  color: #88591f;
}

.inbox-stats .is-unread i,
.inbox-status.is-unread i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #c88c3f;
  box-shadow: 0 0 0 3px rgba(200, 140, 63, 0.12);
}

.inbox-stats .is-read {
  color: #3b6a5d;
}

.inbox-stats .is-read :deep(svg) {
  color: #2f8c74;
}

.mark-all-button,
.mark-read-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 30px;
  padding: 0 10px;
  border: 1px solid rgba(13, 107, 91, 0.16);
  border-radius: 9px;
  background: #fffefa;
  color: var(--brand-strong);
  font: inherit;
  font-size: 10.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    background 140ms ease,
    border-color 140ms ease,
    opacity 140ms ease;
}

.mark-all-button:hover:not(:disabled),
.mark-read-button:hover:not(:disabled) {
  border-color: rgba(13, 107, 91, 0.3);
  background: var(--brand-wash);
}

.mark-all-button:disabled,
.mark-read-button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.inbox-tabs {
  display: inline-flex;
  gap: 4px;
  margin-bottom: 14px;
  padding: 4px;
  border: 1px solid var(--line-soft);
  border-radius: 11px;
  background: #f6f8f3;
}

.inbox-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 31px;
  padding: 0 11px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--muted-strong);
  font: inherit;
  font-size: 11px;
  font-weight: 650;
  cursor: pointer;
}

.inbox-tab.is-active {
  background: #fffefa;
  color: var(--brand-strong);
  box-shadow: 0 3px 9px rgba(18, 58, 49, 0.07);
}

.tab-count {
  min-width: 19px;
  display: inline-grid;
  place-items: center;
  padding: 1px 5px;
  border-radius: 999px;
  background: #e7ede7;
  color: var(--muted-strong);
  font-size: 9.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.inbox-tab.is-active .tab-count {
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.inbox-state {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 24px 18px;
  border: 1px dashed var(--line);
  border-radius: 15px;
  background: #fafbf7;
}

.state-icon {
  width: 44px;
  height: 44px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: var(--brand-wash);
  color: var(--brand);
}

.inbox-state > div {
  flex: 1;
  min-width: 0;
}

.inbox-state strong {
  color: var(--ink-soft);
  font-size: 14px;
}

.inbox-state p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
}

.inbox-state.is-error {
  border-color: rgba(192, 85, 67, 0.2);
  background: #fdf3ef;
}

.inbox-state.is-error .state-icon {
  background: #fbe7e0;
  color: #ae4d3b;
}

.inbox-state.is-error strong {
  color: #923c2e;
}

.inbox-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  min-height: 200px;
  color: var(--muted);
  font-size: 12.5px;
}

.inbox-loading :deep(svg) {
  color: var(--brand);
}

.inbox-list {
  display: flex;
  flex-direction: column;
  gap: 13px;
}

.inbox-item {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: #fff;
}

.inbox-item.is-unread {
  border-color: rgba(191, 133, 62, 0.28);
  box-shadow: 0 8px 20px rgba(133, 92, 39, 0.055);
}

.inbox-item-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 15px 17px 13px;
  border-bottom: 1px solid var(--line-soft);
  background: linear-gradient(95deg, rgba(236, 246, 240, 0.78), rgba(252, 248, 240, 0.7));
}

.inbox-item.is-unread .inbox-item-header {
  background: linear-gradient(95deg, rgba(252, 245, 232, 0.9), rgba(248, 250, 244, 0.75));
}

.inbox-item-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 4px;
}

.inbox-item-tag {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--brand);
  color: #fffdf8;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.inbox-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 9.5px;
  font-weight: 650;
  line-height: 1.45;
}

.inbox-status.is-unread {
  background: #f7ead3;
  color: #88591f;
}

.inbox-status.is-read {
  background: #e7f3ed;
  color: #326b5c;
}

.inbox-item h3 {
  margin: 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 750;
  line-height: 1.5;
}

.inbox-time {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--muted);
  font-size: 10.5px;
  white-space: nowrap;
}

.inbox-message {
  padding: 15px 18px 12px;
  font-size: 12.5px;
  line-height: 1.8;
}

.inbox-message.markdown-body h2 {
  margin: 18px 0 9px;
  font-size: 16.5px;
}

.inbox-message.markdown-body h3 {
  font-size: 13.5px;
}

.inbox-item-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  padding: 9px 18px;
  border-top: 1px dashed var(--line);
  background: #fafcf8;
  color: var(--muted);
  font-size: 10px;
}

.footer-spacer {
  flex: 1;
}

.read-done {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #427364;
  font-size: 10px;
  font-weight: 600;
}

.read-done :deep(svg) {
  color: #2f8c74;
}

@media (max-width: 560px) {
  .inbox-header {
    padding: 18px;
  }

  .inbox-body {
    padding: 15px 18px 20px;
  }

  .inbox-item-header {
    flex-direction: column;
    gap: 5px;
  }

  .inbox-overview {
    align-items: stretch;
    flex-direction: column;
  }

  .mark-all-button {
    width: 100%;
  }

  .inbox-tabs {
    display: flex;
  }

  .inbox-tab {
    flex: 1;
    justify-content: center;
    padding: 0 6px;
  }
}
</style>
