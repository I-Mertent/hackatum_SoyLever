// Types mirror modules/shared/src/shared/models.py — keep them in sync.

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
}

/** An error the server explained (its `detail` message), e.g. "no cases generated". */
export class ApiError extends Error {}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
    if (typeof body?.detail === 'string') throw new ApiError(body.detail)
    throw new Error(`${res.status} ${res.statusText}`)
  }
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
  if (!res.ok || !res.body) throw new Error(`${res.status} ${res.statusText}`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    onChunk(decoder.decode(value, { stream: true }))
  }
}
