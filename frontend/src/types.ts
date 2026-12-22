export interface Patient {
  patient_id: string
  inpatient_no: string | null
  name: string
  age: number | null
  gender: string | null
  department: string | null
  bed_no: string | null
  allergy: string | null
  diagnosis: string | null
  medication: string | null
  chief_complaint: string | null
}

export interface PatientSearchResponse {
  keyword: string
  results: Patient[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface DiagnosisRecord {
  id: number
  patient_id: string
  diagnosis_advice: string
  confirmed_by: string | null
  created_at: string | null
  patient_name?: string | null
  inpatient_no?: string | null
}

export interface DiagnosisRecordsResponse {
  keyword?: string
  patient_id?: string
  records: DiagnosisRecord[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface EvaluationCheck {
  key: string
  label: string
  passed: boolean
  detail: string
  weight?: number
  earned?: number
  critical?: boolean
}

export interface CredibilityDimension {
  key: string
  label: string
  weight: number
  earned: number
  passed: boolean
  critical: boolean
  detail: string
}

export interface CredibilityDeduction {
  key: string
  label: string
  points: number
  reason: string
}

export interface CredibilityScoring {
  version: string
  kind: 'deterministic_rule_compliance' | 'not_scored' | string
  scale: number
  points: number
  max_points: number
  pass_threshold: number
  pass: boolean
  veto: boolean
  blocked?: boolean
  grade: string
  grade_label: string
  headline: string
  disclaimer: string
  dimensions: CredibilityDimension[]
  deductions: CredibilityDeduction[]
  veto_reasons: string[]
}

export interface Evaluation {
  score: number
  pass: boolean
  issues: string[]
  critical?: boolean
  checks?: EvaluationCheck[]
  blocked?: boolean
  evidence_sufficient?: boolean
  can_write_ehr?: boolean
  scoring?: CredibilityScoring
}

export interface DoctorProfile {
  id: string
  name: string
  email: string | null
  title: string | null
  department: string | null
}

export interface DoctorListResponse {
  doctors: DoctorProfile[]
}

export interface WorkflowStep {
  key: string
  label: string
  status: 'pending' | 'active' | 'done' | 'blocked' | 'waiting' | 'skipped' | 'warning'
}

export interface EvidenceAssessment {
  sufficient: boolean
  patient_verified: boolean
  patient_id: string | null
  patient: Patient | null
  knowledge_hits: number
  sources: string[]
  issues: string[]
}

export interface BoundaryNotice {
  code: string
  title: string
  message: string
  can_write_ehr: boolean
}

export interface NotificationOutcome {
  channel: 'email' | 'in_app'
  requested: boolean
  status: 'sent' | 'not_configured' | 'unavailable' | 'failed' | 'not_requested' | string
  recipient?: string | null
  message: string
  notification_id?: number
}

export interface ConfirmDiagnosisPayload {
  task_id: string
  diagnosis_advice: string
  confirmed: boolean
  doctor_id: string
  notify_email: boolean
  notify_in_app: boolean
}

export interface ConfirmDiagnosisResponse {
  status: string
  message?: string
  task_id?: string
  task_status?: string
  patient_id?: string
  patient?: Patient | null
  reviewer?: string
  doctor?: DoctorProfile
  writer_result?: {
    status?: string
    message?: string
    record_id?: number
    patient_id?: string
    confirmed_by?: string
    created_at?: string
  }
  notifications?: NotificationOutcome[]
  completed_at?: string
  workflow?: {
    ehr_write?: string
    notify?: string
  }
}

export interface HealthResponse {
  status: string
  service: string
}

export interface StatusEvent {
  type: 'status'
  stage: string
  message: string
}

export interface DeltaEvent {
  type: 'delta'
  content: string
}

export interface ResetEvent {
  type: 'reset'
}

export interface ToolStartEvent {
  type: 'tool_start'
  name: string
  label: string
}

export interface ToolEndEvent {
  type: 'tool_end'
  name: string
  label: string
  status: string
  summary: string
}

export interface WorkflowEvent {
  type: 'workflow'
  steps: WorkflowStep[]
}

export interface ThreadHistoryItem {
  question: string
}

export interface ThreadEvent {
  type: 'thread'
  thread_id: string
  turn_count: number
  history: ThreadHistoryItem[]
}

export interface EvaluationEvent {
  type: 'evaluation'
  evaluation: Evaluation | null
  need_human_confirm?: boolean
}

export interface StepActivityEvent {
  type: 'step_activity'
  step: string
  title: string
  detail: string
  status: string
}

/** Client-side timeline entry rendered in the workflow step detail panel. */
export interface StepActivityRecord {
  id: number
  step: string
  title: string
  detail: string
  tone: string
  time: string
}

export interface DoneEvent {
  type: 'done'
  evaluation: Evaluation | null
  need_human_confirm: boolean
  diagnosis_advice: string[]
  task_id: string | null
  can_write_ehr: boolean
  evidence: EvidenceAssessment
  boundary: BoundaryNotice | null
  thread_id: string | null
  context_turns: number
}

export interface ErrorEvent {
  type: 'error'
  code: string
  message: string
}

export type StreamEvent =
  | StatusEvent
  | DeltaEvent
  | ResetEvent
  | ToolStartEvent
  | ToolEndEvent
  | WorkflowEvent
  | ThreadEvent
  | EvaluationEvent
  | StepActivityEvent
  | DoneEvent
  | ErrorEvent

export interface ToolStep {
  name: string
  label: string
  state: 'active' | 'done'
  status?: string
  summary?: string
}

export type ReportState = 'idle' | 'streaming' | 'completed' | 'cancelled' | 'error'

export type ReviewIntent = 'review' | 'draft'

export type ApiStatus = 'checking' | 'online' | 'offline'

export type ToastTone = 'success' | 'error' | 'info'

export interface InAppNotification {
  id: number
  doctor_id: string
  task_id: string | null
  patient_id: string | null
  channel: 'in_app'
  recipient: string | null
  subject: string | null
  body: string | null
  status: string
  error_message: string | null
  created_at: string
  read_at: string | null
}

export interface DoctorNotificationsResponse {
  doctor_id: string
  status: 'all' | 'unread' | 'read'
  total_count: number
  unread_count: number
  read_count: number
  filtered_count: number
  page: number
  page_size: number
  total_pages: number
  notifications: InAppNotification[]
}

export interface ReviewTaskCredibility {
  score: number
  pass: boolean
  grade: string | null
  grade_label: string | null
}

export interface ReviewTaskSummary {
  id: string
  thread_id: string | null
  doctor_id: string | null
  patient_id: string | null
  patient_name: string | null
  inpatient_no: string | null
  department: string | null
  status: string
  status_label: string
  status_tone: 'waiting' | 'written' | 'blocked' | string
  can_write_ehr: boolean
  question_preview: string
  question_length: number
  credibility: ReviewTaskCredibility | null
  created_at: string
  updated_at: string
  written_record_id: number | null
}

export type ReviewTaskFilter = 'all' | 'awaiting_review' | 'written' | 'blocked'

export interface ReviewTaskHistoryResponse {
  doctor_id: string | null
  status: ReviewTaskFilter
  counts: Record<ReviewTaskFilter, number>
  tasks: ReviewTaskSummary[]
  total: number
  page: number
  page_size: number
  total_pages: number
}
