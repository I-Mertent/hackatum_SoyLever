import { HeartPulse, LoaderCircle, UserRoundPlus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, createSession, getSession, type Session } from './api'
import { ChatTile } from './components/ChatTile'
import { NotesTile } from './components/NotesTile'
import { PatientTile } from './components/PatientTile'

const STORAGE_KEY = 'soylever.sessionId'

/** Resume the stored session if the backend still has it, otherwise start a new one. */
async function loadSession(): Promise<Session> {
  const stored = localStorage.getItem(STORAGE_KEY)
  const session = (stored && (await getSession(stored))) || (await createSession())
  localStorage.setItem(STORAGE_KEY, session.id)
  return session
}

/** The server's explanation if it gave one, otherwise null (server unreachable). */
type LoadError = { detail: string | null }

function toLoadError(err: unknown): LoadError {
  return { detail: err instanceof ApiError ? err.message : null }
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [error, setError] = useState<LoadError | null>(null)

  useEffect(() => {
    loadSession().then(setSession, (err) => setError(toLoadError(err)))
  }, [])

  async function newPatient() {
    setSession(null)
    setError(null)
    localStorage.removeItem(STORAGE_KEY)
    loadSession().then(setSession, (err) => setError(toLoadError(err)))
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-slate-200/80 bg-white/80 px-6 py-3 backdrop-blur">
        <div className="flex items-center gap-3">
          <div className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-teal-500 to-cyan-600 text-white shadow-sm">
            <HeartPulse className="size-5" strokeWidth={2.2} />
          </div>
          <div>
            <h1 className="text-[15px] font-semibold leading-tight tracking-tight text-slate-900">SoyLever</h1>
            <p className="text-xs text-slate-500">Patient Encounter Simulator</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void newPatient()}
          className="flex items-center gap-2 rounded-xl bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-sm ring-1 ring-slate-200 transition hover:bg-slate-50 hover:text-slate-900"
        >
          <UserRoundPlus className="size-4" />
          New patient
        </button>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto p-4 lg:overflow-hidden lg:p-5">
        {error ? (
          <div className="grid h-full place-items-center text-center">
            <div>
              <p className="font-semibold text-slate-900">
                {error.detail ? 'No patient available' : 'Cannot reach the server'}
              </p>
              <p className="mt-1 max-w-md text-sm text-slate-500">
                {error.detail ?? 'Is the backend running on port 8000?'}
              </p>
            </div>
          </div>
        ) : !session ? (
          <div className="grid h-full place-items-center">
            <LoaderCircle className="size-6 animate-spin text-teal-600" />
          </div>
        ) : (
          <div
            key={session.id}
            className="grid auto-rows-[minmax(28rem,auto)] gap-4 lg:h-full lg:auto-rows-auto lg:grid-cols-[minmax(280px,340px)_1fr_minmax(260px,320px)] lg:gap-5"
          >
            <PatientTile sessionId={session.id} intake={session.intake} initialChecks={session.vital_checks} />
            <ChatTile sessionId={session.id} intake={session.intake} initial={session.messages} />
            <NotesTile sessionId={session.id} initial={session.notes.content} />
          </div>
        )}
      </main>
    </div>
  )
}
