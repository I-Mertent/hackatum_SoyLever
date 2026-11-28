import { ArrowLeft, ArrowUp, ClipboardCheck, LoaderCircle, Plus, Send, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { ApiError, MAX_HYPOTHESES, submitAssessment, type Feedback } from '../api'
import { Tile } from './Tile'

interface Draft {
  key: number
  diagnosis: string
  findingsFor: string
  findingsAgainst: string
}

let nextKey = 0
const emptyDraft = (): Draft => ({ key: nextKey++, diagnosis: '', findingsFor: '', findingsAgainst: '' })

/** One finding per line; blank lines and list markers are dropped. */
function lines(text: string): string[] {
  return text
    .split('\n')
    .map((l) => l.replace(/^\s*[-*•]\s*/, '').trim())
    .filter(Boolean)
}

const RANK_LABEL = ['Most likely', 'Second', 'Third']

function FindingsField({ label, tone, value, onChange, disabled }: {
  label: string
  tone: 'for' | 'against'
  value: string
  onChange: (v: string) => void
  disabled: boolean
}) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
        <span className={`size-1.5 rounded-full ${tone === 'for' ? 'bg-emerald-500' : 'bg-rose-500'}`} />
        {label}
      </span>
      <textarea
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        rows={3}
        placeholder="One finding per line"
        className="scroll-thin w-full resize-y rounded-xl bg-slate-50 px-3 py-2 text-sm leading-6 text-slate-800 ring-1 ring-slate-200 outline-none transition placeholder:text-slate-400 focus:bg-white focus:ring-2 focus:ring-teal-500/60 disabled:opacity-60"
      />
    </label>
  )
}

export function AssessmentTile({ sessionId, onBack, onFeedback, onEnded }: {
  sessionId: string
  onBack: () => void
  onFeedback: (feedback: Feedback) => void
  /** The visit ended but the review failed: the feedback view offers a retry. */
  onEnded: (error: string) => void
}) {
  const [drafts, setDrafts] = useState<Draft[]>([emptyDraft()])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const update = (key: number, patch: Partial<Draft>) =>
    setDrafts((ds) => ds.map((d) => (d.key === key ? { ...d, ...patch } : d)))

  const moveUp = (i: number) =>
    setDrafts((ds) => [...ds.slice(0, i - 1), ds[i], ds[i - 1], ...ds.slice(i + 1)])

  const filled = drafts.filter((d) => d.diagnosis.trim())
  const canSubmit = filled.length > 0 && filled.length === drafts.length && !busy

  async function submit() {
    if (!canSubmit) return
    setBusy(true)
    setError(null)
    try {
      const feedback = await submitAssessment(sessionId, {
        differential: drafts.map((d) => ({
          diagnosis: d.diagnosis.trim(),
          findings_for: lines(d.findingsFor),
          findings_against: lines(d.findingsAgainst),
        })),
      })
      onFeedback(feedback)
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0
      const message = err instanceof ApiError ? err.message : 'Could not reach the server.'
      // 502/504: the visit has ended, only the review failed.
      if (status === 502 || status === 504) onEnded(message)
      else setError(message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Tile
      title="Assessment"
      icon={ClipboardCheck}
      action={
        <button
          type="button"
          onClick={onBack}
          disabled={busy}
          className="flex items-center gap-1.5 text-xs font-medium text-slate-500 transition hover:text-slate-900 disabled:opacity-50"
        >
          <ArrowLeft className="size-3.5" />
          Back to consultation
        </button>
      }
    >
      <div className="scroll-thin flex-1 space-y-4 overflow-y-auto bg-slate-50/40 px-5 py-5">
        <div>
          <p className="font-semibold text-slate-900">Your differential diagnosis</p>
          <p className="mt-0.5 text-sm text-slate-500">
            Up to {MAX_HYPOTHESES} diagnoses, most likely first, each with the findings that speak for and
            against it. Your notes stay open on the right.
          </p>
        </div>

        {drafts.map((d, i) => (
          <div key={d.key} className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200/80">
            <div className="mb-3 flex items-center gap-3">
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-teal-600 text-xs font-semibold text-white">
                {i + 1}
              </span>
              <input
                value={d.diagnosis}
                disabled={busy}
                autoFocus={i === drafts.length - 1}
                onChange={(e) => update(d.key, { diagnosis: e.target.value })}
                placeholder={`${RANK_LABEL[i]} diagnosis`}
                className="min-w-0 flex-1 border-b border-slate-200 bg-transparent pb-1 text-[15px] font-medium text-slate-900 outline-none transition placeholder:font-normal placeholder:text-slate-400 focus:border-teal-500 disabled:opacity-60"
              />
              {i > 0 && (
                <button
                  type="button"
                  onClick={() => moveUp(i)}
                  disabled={busy}
                  aria-label="Rank higher"
                  title="Rank higher"
                  className="grid size-7 place-items-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
                >
                  <ArrowUp className="size-4" />
                </button>
              )}
              {drafts.length > 1 && (
                <button
                  type="button"
                  onClick={() => setDrafts((ds) => ds.filter((x) => x.key !== d.key))}
                  disabled={busy}
                  aria-label="Remove diagnosis"
                  title="Remove"
                  className="grid size-7 place-items-center rounded-lg text-slate-400 transition hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="size-4" />
                </button>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <FindingsField
                label="Findings for"
                tone="for"
                value={d.findingsFor}
                disabled={busy}
                onChange={(v) => update(d.key, { findingsFor: v })}
              />
              <FindingsField
                label="Findings against"
                tone="against"
                value={d.findingsAgainst}
                disabled={busy}
                onChange={(v) => update(d.key, { findingsAgainst: v })}
              />
            </div>
          </div>
        ))}

        {drafts.length < MAX_HYPOTHESES && (
          <button
            type="button"
            onClick={() => setDrafts((ds) => [...ds, emptyDraft()])}
            disabled={busy}
            className="flex w-full items-center justify-center gap-2 rounded-2xl px-4 py-3 text-sm font-medium text-teal-700 outline-1 -outline-offset-1 outline-slate-300 outline-dashed transition hover:bg-teal-50/60 hover:outline-teal-400"
          >
            <Plus className="size-4" />
            Add a differential diagnosis
          </button>
        )}
      </div>

      <div className="border-t border-slate-100 bg-white p-4">
        {error && <p className="mb-2 text-xs text-rose-600">{error}</p>}
        <div className="flex items-center justify-between gap-3">
          <p className="text-[11px] text-slate-400">
            Submitting ends the visit. The chat, vitals and notes are then closed.
          </p>
          <button
            type="button"
            onClick={() => void submit()}
            disabled={!canSubmit}
            className="flex shrink-0 items-center gap-2 rounded-xl bg-teal-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-teal-700 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {busy ? <LoaderCircle className="size-4 animate-spin" /> : <Send className="size-4" />}
            {busy ? 'Reviewing…' : 'Submit and end visit'}
          </button>
        </div>
      </div>
    </Tile>
  )
}
