import { ArrowUp, MessagesSquare, Stethoscope } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { ApiError, sendMessage, type ChatMessage, type PatientIntake } from '../api'
import { Tile } from './Tile'

function TypingDots() {
  return (
    <span className="inline-flex items-center gap-1 py-1">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="typing-dot size-1.5 rounded-full bg-slate-400"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  )
}

export function Bubble({ message, patientInitial }: { message: ChatMessage; patientInitial: string }) {
  const isStudent = message.role === 'student'
  return (
    <div className={`flex items-end gap-2.5 ${isStudent ? 'flex-row-reverse' : ''}`}>
      <div
        className={`grid size-8 shrink-0 place-items-center rounded-full text-xs font-semibold ${
          isStudent ? 'bg-slate-800 text-white' : 'bg-gradient-to-br from-teal-500 to-cyan-600 text-white'
        }`}
      >
        {isStudent ? <Stethoscope className="size-4" /> : patientInitial}
      </div>
      <div
        className={`max-w-[75%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed shadow-sm ${
          isStudent
            ? 'rounded-br-md bg-teal-600 text-white'
            : 'rounded-bl-md bg-slate-50 text-slate-800 ring-1 ring-slate-200/80'
        }`}
      >
        {message.content || <TypingDots />}
      </div>
    </div>
  )
}

export function ChatTile({
  sessionId,
  intake,
  initial,
}: {
  sessionId: string
  intake: PatientIntake
  initial: ChatMessage[]
}) {
  const [messages, setMessages] = useState<ChatMessage[]>(initial)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  // Grow the input with its content, up to a limit.
  useEffect(() => {
    const el = input.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [draft])

  async function send() {
    const content = draft.trim()
    if (!content || busy) return
    const now = new Date().toISOString()
    setDraft('')
    setError(null)
    setBusy(true)
    setMessages((m) => [
      ...m,
      { role: 'student', content, created_at: now },
      { role: 'patient', content: '', created_at: now },
    ])
    try {
      await sendMessage(sessionId, content, (chunk) =>
        setMessages((m) => {
          const last = m[m.length - 1]
          return [...m.slice(0, -1), { ...last, content: last.content + chunk }]
        }),
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The patient could not respond. Please try again.')
      setMessages((m) => (m[m.length - 1]?.content ? m : m.slice(0, -1)))
    } finally {
      setBusy(false)
      input.current?.focus()
    }
  }

  const firstName = intake.name.split(' ')[0]

  return (
    <Tile
      title="Consultation"
      icon={MessagesSquare}
      action={
        <span className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
          <span className="relative flex size-2">
            <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-60" />
            <span className="relative inline-flex size-2 rounded-full bg-emerald-500" />
          </span>
          {intake.name} is in the room
        </span>
      }
    >
      <div ref={scroller} className="scroll-thin flex-1 space-y-4 overflow-y-auto bg-slate-50/40 px-5 py-6">
        {messages.length === 0 ? (
          <div className="grid h-full place-items-center">
            <div className="max-w-sm text-center">
              <div className="mx-auto mb-4 grid size-14 place-items-center rounded-2xl bg-teal-50 text-teal-600 ring-1 ring-teal-100">
                <Stethoscope className="size-7" />
              </div>
              <p className="font-semibold text-slate-900">{firstName} is waiting for you</p>
              <p className="mt-1 text-sm text-slate-500">
                Introduce yourself and take a history as you would in a real consultation.
              </p>
            </div>
          </div>
        ) : (
          messages.map((m, i) => <Bubble key={i} message={m} patientInitial={firstName[0]} />)
        )}
      </div>

      <div className="border-t border-slate-100 bg-white p-4">
        {error && <p className="mb-2 text-xs text-rose-600">{error}</p>}
        <div className="flex items-end gap-2 rounded-2xl bg-slate-50 p-2 ring-1 ring-slate-200 transition focus-within:bg-white focus-within:ring-2 focus-within:ring-teal-500/60">
          <textarea
            ref={input}
            rows={1}
            value={draft}
            autoFocus
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                void send()
              }
            }}
            placeholder={`Ask ${firstName} something…`}
            className="scroll-thin max-h-40 flex-1 resize-none bg-transparent px-2 py-1.5 text-[15px] text-slate-800 outline-none placeholder:text-slate-400"
          />
          <button
            type="button"
            onClick={() => void send()}
            disabled={busy || !draft.trim()}
            aria-label="Send message"
            className="grid size-9 shrink-0 place-items-center rounded-xl bg-teal-600 text-white shadow-sm transition hover:bg-teal-700 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            <ArrowUp className="size-4.5" strokeWidth={2.5} />
          </button>
        </div>
        <p className="mt-2 text-center text-[11px] text-slate-400">
          Enter to send · Shift + Enter for a new line
        </p>
      </div>
    </Tile>
  )
}
