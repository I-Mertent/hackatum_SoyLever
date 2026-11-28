import { Check, LoaderCircle, NotebookPen } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { saveNotes } from '../api'
import { Tile } from './Tile'

type Status = 'idle' | 'saving' | 'saved' | 'error'

export function NotesTile({ sessionId, initial }: { sessionId: string; initial: string }) {
  const [content, setContent] = useState(initial)
  const [status, setStatus] = useState<Status>(initial ? 'saved' : 'idle')
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(timer.current), [])

  function onChange(value: string) {
    setContent(value)
    setStatus('saving')
    window.clearTimeout(timer.current)
    // Autosave shortly after the student stops typing.
    timer.current = window.setTimeout(() => {
      saveNotes(sessionId, value)
        .then(() => setStatus('saved'))
        .catch(() => setStatus('error'))
    }, 600)
  }

  const indicator = {
    idle: null,
    saving: (
      <span className="flex items-center gap-1 text-xs text-slate-400">
        <LoaderCircle className="size-3 animate-spin" /> Saving
      </span>
    ),
    saved: (
      <span className="flex items-center gap-1 text-xs text-teal-600">
        <Check className="size-3" /> Saved
      </span>
    ),
    error: <span className="text-xs text-rose-600">Could not save</span>,
  }[status]

  return (
    <Tile title="Notes" icon={NotebookPen} action={indicator}>
      <textarea
        value={content}
        onChange={(e) => onChange(e.target.value)}
        placeholder={'Onset, character, radiation…\nRisk factors…\nDifferential diagnosis…'}
        className="scroll-thin flex-1 resize-none bg-[linear-gradient(transparent_27px,var(--color-slate-100)_28px)] bg-[length:100%_28px] bg-local px-5 py-1 text-sm leading-7 text-slate-800 outline-none placeholder:text-slate-400"
      />
    </Tile>
  )
}
