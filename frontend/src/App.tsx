import { ClipboardCheck, LoaderCircle, UserRoundPlus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, createSession, getSession, type Feedback, type Session } from './api'
import { AssessmentTile } from './components/AssessmentTile'
import { ChatTile } from './components/ChatTile'
import { FeedbackTile } from './components/FeedbackTile'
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

/** The visit has ended: the feedback, or why the review failed (both null on resume:
 * the feedback tile then loads it). */
type Ended = { feedback: Feedback | null; error: string | null }

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [error, setError] = useState<LoadError | null>(null)
  /** Centre tile while the visit is open. The chat stays mounted behind the form. */
  const [view, setView] = useState<'chat' | 'assessment'>('chat')
  const [ended, setEnded] = useState<Ended | null>(null)

  function start() {
    loadSession().then(
      (s) => {
        setSession(s)
        setEnded(s.ended ? { feedback: null, error: null } : null)
      },
      (err) => setError(toLoadError(err)),
    )
  }

  useEffect(start, [])

  async function newPatient() {
    setSession(null)
    setError(null)
    setView('chat')
    setEnded(null)
    localStorage.removeItem(STORAGE_KEY)
    start()
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-slate-200/80 bg-white/80 px-6 py-3 backdrop-blur">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="size-9 rounded-full shadow-sm" />
          <div>
            <h1 className="text-[15px] font-semibold leading-tight tracking-tight text-slate-900">PatientZero</h1>
            <p className="text-xs text-slate-500">Patient Encounter Simulator</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {session && !ended && view === 'chat' && (
            <button
              type="button"
              onClick={() => setView('assessment')}
              className="flex items-center gap-2 rounded-xl bg-teal-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-teal-700"
            >
              <ClipboardCheck className="size-4" />
              End visit
            </button>
          )}
          <button
            type="button"
            onClick={() => void newPatient()}
            className="flex items-center gap-2 rounded-xl bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-sm ring-1 ring-slate-200 transition hover:bg-slate-50 hover:text-slate-900"
          >
            <UserRoundPlus className="size-4" />
            New patient
          </button>
        </div>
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
            <PatientTile
              sessionId={session.id}
              intake={session.intake}
              initialChecks={session.vital_checks}
              locked={!!ended}
            />
            {ended ? (
              <FeedbackTile
                sessionId={session.id}
                intake={session.intake}
                initial={ended.feedback}
                initialError={ended.error}
              />
            ) : (
              <>
                {/* Both stay mounted, so the chat and the draft survive switching back. */}
                <div className={view === 'chat' ? 'contents' : 'hidden'}>
                  <ChatTile sessionId={session.id} intake={session.intake} initial={session.messages} />
                </div>
                <div className={view === 'assessment' ? 'contents' : 'hidden'}>
                  <AssessmentTile
                    sessionId={session.id}
                    onBack={() => setView('chat')}
                    onFeedback={(feedback) => setEnded({ feedback, error: null })}
                    onEnded={(error) => setEnded({ feedback: null, error })}
                  />
                </div>
              </>
            )}
            <NotesTile sessionId={session.id} initial={session.notes.content} locked={!!ended} />
          </div>
        )}
      </main>
    </div>
  )
}
