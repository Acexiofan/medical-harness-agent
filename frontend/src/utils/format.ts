import type { Patient } from '../types'

export function formatPatientLabel(
  patient?: Pick<Patient, 'department' | 'name' | 'inpatient_no' | 'patient_id'> | null,
): string {
  if (!patient) return ''
  const department = patient.department?.trim() || '未填写科室'
  const name = patient.name?.trim() || '未命名患者'
  const recordNo = patient.inpatient_no?.trim() || patient.patient_id || '无住院号'
  return `${department}-${name}（${recordNo}）`
}
