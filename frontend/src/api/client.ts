import type {
  ConfirmDiagnosisPayload,
  ConfirmDiagnosisResponse,
  DoctorListResponse,
  DoctorNotificationsResponse,
  DiagnosisRecordsResponse,
  HealthResponse,
  PatientSearchResponse,
  ReviewTaskFilter,
  ReviewTaskHistoryResponse,
  StreamEvent,
} from '../types'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function readError(response: Response): Promise<ApiError> {
  let message = '请求未能完成，请稍后重试。'
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string' && detail.trim()) {
        message = detail
      } else if (Array.isArray(detail) && detail.length > 0) {
        message = '填写内容不符合要求，请检查后重试。'
      }
    }
  } catch {
    // Keep the generic message when the error body is not JSON.
  }
  if (response.status >= 500 && message === '请求未能完成，请稍后重试。') {
    message = '服务暂时不可用，请稍后重试。'
  }
  return new ApiError(message, response.status)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
    })
  } catch {
    throw new ApiError('无法连接到服务，请确认后端已启动后重试。')
  }
  if (!response.ok) {
    throw await readError(response)
  }
  return (await response.json()) as T
}

export function getErrorMessage(error: unknown, fallback = '操作未能完成，请稍后重试。'): string {
  if (error instanceof ApiError) return error.message
  return fallback
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  )
}

export async function checkHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/api/health')
}

export async function getDoctors(): Promise<DoctorListResponse> {
  return request<DoctorListResponse>('/api/doctors')
}

export async function getDoctorNotifications(
  doctorId: string,
  options: {
    status?: 'all' | 'unread' | 'read'
    page?: number
    pageSize?: number
  } = {},
): Promise<DoctorNotificationsResponse> {
  const params = new URLSearchParams({
    status: options.status ?? 'all',
    page: String(options.page ?? 1),
    page_size: String(options.pageSize ?? 8),
  })
  return request<DoctorNotificationsResponse>(
    `/api/doctors/${encodeURIComponent(doctorId)}/notifications?${params.toString()}`,
  )
}

export async function markDoctorNotificationsRead(
  doctorId: string,
): Promise<{
  doctor_id: string
  updated: number
  total_count: number
  unread_count: number
  read_count: number
}> {
  return request(`/api/doctors/${encodeURIComponent(doctorId)}/notifications/read`, {
    method: 'POST',
  })
}

export async function markDoctorNotificationRead(
  doctorId: string,
  notificationId: number,
): Promise<{
  doctor_id: string
  notification_id: number
  updated: number
  total_count: number
  unread_count: number
  read_count: number
}> {
  return request(
    `/api/doctors/${encodeURIComponent(doctorId)}/notifications/${notificationId}/read`,
    { method: 'POST' },
  )
}

export async function searchPatients(
  keyword: string,
  page = 1,
  pageSize = 4,
): Promise<PatientSearchResponse> {
  const params = new URLSearchParams({
    keyword,
    page: String(page),
    page_size: String(pageSize),
  })
  return request<PatientSearchResponse>(
    `/api/patients/search?${params.toString()}`,
  )
}

export async function searchDiagnosisRecords(
  keyword: string,
  page = 1,
  pageSize = 5,
): Promise<DiagnosisRecordsResponse> {
  const params = new URLSearchParams({
    keyword,
    page: String(page),
    page_size: String(pageSize),
  })
  return request<DiagnosisRecordsResponse>(
    `/api/diagnoses/search?${params.toString()}`,
  )
}

export async function getReviewTasks(
  doctorId: string | null,
  options: {
    status?: ReviewTaskFilter
    page?: number
    pageSize?: number
  } = {},
): Promise<ReviewTaskHistoryResponse> {
  const params = new URLSearchParams({
    status: options.status ?? 'all',
    page: String(options.page ?? 1),
    page_size: String(options.pageSize ?? 5),
  })
  if (doctorId) params.set('doctor_id', doctorId)
  return request<ReviewTaskHistoryResponse>(`/api/diagnoses/tasks?${params.toString()}`)
}

export async function confirmDiagnosis(
  payload: ConfirmDiagnosisPayload,
): Promise<ConfirmDiagnosisResponse> {
  return request<ConfirmDiagnosisResponse>('/api/diagnoses/confirm', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

function parseSseBlock(block: string): StreamEvent | null {
  let eventName = 'message'
  const dataLines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) {
      eventName = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).replace(/^ /, ''))
    }
  }
  if (dataLines.length === 0) return null
  try {
    const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
    if (typeof payload.type !== 'string') payload.type = eventName
    return payload as unknown as StreamEvent
  } catch {
    throw new ApiError('服务返回了无法识别的数据，请稍后重试。')
  }
}

export async function streamConsultation(
  question: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
  context: {
    doctorId?: string | null
    patientId?: string | null
    threadId?: string | null
  } = {},
): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/consultations/stream`, {
      method: 'POST',
      headers: {
        Accept: 'text/event-stream',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        question,
        doctor_id: context.doctorId || null,
        patient_id: context.patientId || null,
        thread_id: context.threadId || null,
      }),
      signal,
    })
  } catch (error) {
    if (isAbortError(error)) throw error
    throw new ApiError('无法连接到服务，请确认后端已启动后重试。')
  }

  if (!response.ok) throw await readError(response)
  if (!response.body) throw new ApiError('当前浏览器不支持流式输出，请更换浏览器后重试。')

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finished = false

  const dispatch = (block: string) => {
    const event = parseSseBlock(block)
    if (!event) return
    if (event.type === 'done' || event.type === 'error') finished = true
    onEvent(event)
    if (event.type === 'error') throw new ApiError(event.message)
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() ?? ''
      for (const block of blocks) dispatch(block)
    }
    buffer += decoder.decode()
    if (buffer.trim()) dispatch(buffer)
    if (!finished) {
      throw new ApiError('输出连接提前中断，请重新生成。')
    }
  } finally {
    reader.releaseLock()
  }
}
