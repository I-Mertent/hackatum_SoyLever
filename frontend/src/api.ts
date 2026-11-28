// Types mirror modules/shared/src/shared/models.py and assessment.py — keep them in sync.

export type Role = 'student' | 'patient'

export interface PatientIntake {
  name: string
  age: number
  sex: 'female' | 'male' | 'other'
  occupation: string | null
  reason_for_visit: string
}

export type VitalKind = 'heart_rate' | 'blood_pressure' | 'temperature' | 'respiratory_rate' | 'spo2'

/** A vital the student checked; `value` is null if it was not measured at this visit. */
export interface VitalCheck {
  kind: VitalKind
  value: string | null
  unit: string | null
  checked_at: string
}

export interface ChatMessage {
  role: Role
  content: string
  created_at: string
}

export interface Notes {
  content: string
  updated_at: string | null
}

export interface Session {
  id: string
  intake: PatientIntake
  messages: ChatMessage[]
  notes: Notes
  vital_checks: VitalCheck[]
  /** The assessment was submitted: chat, vitals and notes are closed. */
  ended: boolean
  assessment: Assessment | null
}

// --- End of the visit: the student's assessment and the feedback on it -------------

export const MAX_HYPOTHESES = 3

export interface Hypothesis {
  diagnosis: string
  findings_for: string[]
  findings_against: string[]
}

export interface Assessment {
  /** Most likely first. */
  differential: Hypothesis[]
  submitted_at?: string
}

export interface Evidence {
  id: string
  source: 'intake' | 'history' | 'vital' | 'said'
  tier: string | null
  text: string
  disclosed: boolean
  how: string | null
  turn: number | null
}

export type FindingStatus = 'disclosed' | 'not_elicited' | 'consistent_negative' | 'wrong'

export interface FindingCheck {
  finding: string
  evidence_ids: string[]
  status: FindingStatus
  direction: 'correct' | 'reversed' | 'irrelevant'
  comment: string
}

export interface MissedEvidence {
  evidence_id: string
  belongs: 'for' | 'against'
  why: string
}

export interface HypothesisReview {
  diagnosis: string
  matches_true_diagnosis: boolean
  plausibility: 'plausible' | 'possible_but_unlikely' | 'implausible'
  findings_for: FindingCheck[]
  findings_against: FindingCheck[]
  missed_evidence: MissedEvidence[]
  comment: string
}

export interface WorthAsking {
  evidence_id: string
  why: string
}

export interface RelevantVital {
  evidence_id: string
  why: string
}

export interface Review {
  hypotheses: HypothesisReview[]
  /** Vitals worth checking for this presentation (the reviewer's judgement), checked or not. */
  relevant_vitals: RelevantVital[]
  worth_asking: WorthAsking[]
  summary: string
}

/** Names the true diagnosis: the server sends it only after the visit ended. */
export interface Feedback {
  diagnosis: string
  /** 1-3: where the student placed it; null if not in the differential. */
  true_diagnosis_rank: number | null
  review: Review
  evidence: Evidence[]
  review_issues: string[]
  created_at: string
}

/** An error the server explained (its `detail` message), e.g. "no cases generated". */
export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function fail(res: Response): Promise<never> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
  if (typeof body?.detail === 'string') throw new ApiError(body.detail, res.status)
  throw new Error(`${res.status} ${res.statusText}`)
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) await fail(res)
  return res.json() as Promise<T>
}

export async function createSession(): Promise<Session> {
  return json(await fetch('/api/sessions', { method: 'POST' }))
}

export async function getSession(id: string): Promise<Session | null> {
  const res = await fetch(`/api/sessions/${id}`)
  if (res.status === 404) return null
  return json(res)
}

export async function checkVital(id: string, kind: VitalKind): Promise<VitalCheck> {
  return json(await fetch(`/api/sessions/${id}/vitals/${kind}`, { method: 'POST' }))
}

export async function saveNotes(id: string, content: string): Promise<Notes> {
  return json(
    await fetch(`/api/sessions/${id}/notes`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    }),
  )
}

/** Send a student message; calls `onChunk` for each streamed piece of the reply. */
export async function sendMessage(
  id: string,
  content: string,
  onChunk: (text: string) => void,
): Promise<void> {
  const res = await fetch(`/api/sessions/${id}/messages`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content }),
  })
  if (!res.ok) await fail(res)
  if (!res.body) throw new Error('Empty response')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    onChunk(decoder.decode(value, { stream: true }))
  }
}

/** End the visit and get the feedback. A 503 leaves the visit open (no reviewer); after
 * a 502 or 504 the visit has ended and `retryFeedback` runs the review again. */
export async function submitAssessment(id: string, assessment: Assessment): Promise<Feedback> {
  return json(
    await fetch(`/api/sessions/${id}/assessment`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(assessment),
    }),
  )
}

export async function getFeedback(id: string): Promise<Feedback | null> {
  const res = await fetch(`/api/sessions/${id}/feedback`)
  if (res.status === 404) return null
  return json(res)
}

export async function retryFeedback(id: string): Promise<Feedback> {
  return json(await fetch(`/api/sessions/${id}/feedback`, { method: 'POST' }))
}
