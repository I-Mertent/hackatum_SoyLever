import {
  CircleAlert,
  CircleCheck,
  CircleHelp,
  CircleX,
  GraduationCap,
  Lightbulb,
  LoaderCircle,
  RotateCw,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  ApiError,
  getFeedback,
  getSession,
  retryFeedback,
  type ChatMessage,
  type Evidence,
  type Feedback,
  type FindingCheck,
  type HypothesisReview,
  type PatientIntake,
} from '../api'
import { Bubble } from './ChatTile'
import { Tile } from './Tile'

// --- Labels and colours --------------------------------------------------------------

const STATUS: Record<FindingCheck['status'], { icon: LucideIcon; label: string; cls: string }> = {
  disclosed: { icon: CircleCheck, label: 'Found in the visit', cls: 'text-emerald-600' },
  consistent_negative: { icon: CircleCheck, label: 'Correct negative', cls: 'text-emerald-600' },
  not_elicited: { icon: CircleHelp, label: 'True, but not found in the visit', cls: 'text-amber-500' },
  wrong: { icon: CircleX, label: 'Not true for this patient', cls: 'text-rose-600' },
}

const DIRECTION: Record<FindingCheck['direction'], string | null> = {
  correct: null,
  reversed: 'Argues the other way',
  irrelevant: 'Hardly relevant',
}

const PLAUSIBILITY: Record<HypothesisReview['plausibility'], { label: string; cls: string }> = {
  plausible: { label: 'Plausible', cls: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
  possible_but_unlikely: { label: 'Possible, but unlikely', cls: 'bg-amber-50 text-amber-700 ring-amber-200' },
  implausible: { label: 'Implausible', cls: 'bg-rose-50 text-rose-700 ring-rose-200' },
}

function rankText(rank: number | null): { title: string; cls: string } {
  if (rank === 1) return { title: 'Your most likely diagnosis', cls: 'bg-emerald-100 text-emerald-800' }
  if (rank) return { title: `Number ${rank} in your differential`, cls: 'bg-amber-100 text-amber-800' }
  return { title: 'Not in your differential', cls: 'bg-rose-100 text-rose-800' }
}

// --- Pieces ---------------------------------------------------------------------------

function Heading({ children }: { children: ReactNode }) {
  return <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{children}</h3>
}

function Finding({ check }: { check: FindingCheck }) {
  const s = STATUS[check.status]
  const direction = DIRECTION[check.direction]
  return (
    <li className="flex gap-2.5">
      <s.icon className={`mt-0.5 size-4 shrink-0 ${s.cls}`} aria-label={s.label} />
      <div className="min-w-0">
        <p className="text-sm text-slate-800">
          {check.finding}
          <span className={`ml-2 text-[11px] font-medium ${s.cls}`}>{s.label}</span>
          {direction && (
            <span className="ml-2 rounded-md bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-700 ring-1 ring-amber-200">
              {direction}
            </span>
          )}
        </p>
        {check.comment && <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{check.comment}</p>}
      </div>
    </li>
  )
}

function FindingList({ title, checks }: { title: string; checks: FindingCheck[] }) {
  return (
    <div>
      <p className="mb-1.5 text-xs font-medium text-slate-500">{title}</p>
      {checks.length ? (
        <ul className="space-y-2">
          {checks.map((c, i) => (
            <Finding key={i} check={c} />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-slate-400">None given</p>
      )}
    </div>
  )
}

function HypothesisCard({ rank, review, evidence }: {
  rank: number
  review: HypothesisReview
  evidence: Map<string, Evidence>
}) {
  const p = PLAUSIBILITY[review.plausibility]
  return (
    <div
      className={`rounded-2xl bg-white p-4 shadow-sm ring-1 ${
        review.matches_true_diagnosis ? 'ring-2 ring-emerald-300' : 'ring-slate-200/80'
      }`}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span
          className={`grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold text-white ${
            review.matches_true_diagnosis ? 'bg-emerald-600' : 'bg-slate-700'
          }`}
        >
          {rank}
        </span>
        <p className="min-w-0 flex-1 text-[15px] font-semibold text-slate-900">{review.diagnosis}</p>
        {review.matches_true_diagnosis && (
          <span className="flex items-center gap-1 text-xs font-semibold text-emerald-700">
            <CircleCheck className="size-3.5" /> Correct diagnosis
          </span>
        )}
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${p.cls}`}>{p.label}</span>
      </div>
      {review.comment && <p className="mt-2.5 text-sm leading-relaxed text-slate-600">{review.comment}</p>}

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <FindingList title="Your findings for" checks={review.findings_for} />
        <FindingList title="Your findings against" checks={review.findings_against} />
      </div>

      {review.missed_evidence.length > 0 && (
        <div className="mt-4 rounded-xl bg-slate-50 px-3.5 py-3 ring-1 ring-slate-100">
          <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-600">
            <CircleAlert className="size-3.5 text-amber-500" />
            You learned this but did not use it
          </p>
          <ul className="space-y-1.5">
            {review.missed_evidence.map((m) => (
              <li key={m.evidence_id} className="text-sm text-slate-700">
                <span className="font-medium">{evidence.get(m.evidence_id)?.text ?? m.evidence_id}</span>
                <span
                  className={`ml-2 text-[11px] font-medium ${m.belongs === 'for' ? 'text-emerald-600' : 'text-rose-600'}`}
                >
                  speaks {m.belongs}
                </span>
                {m.why && <span className="block text-xs text-slate-500">{m.why}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function Stat({ label, value, total, empty }: { label: string; value: number; total: number; empty?: string }) {
  const pct = total ? Math.round((value / total) * 100) : 0
  return (
    <div className="rounded-xl bg-white/70 px-3.5 py-2.5 ring-1 ring-slate-200/70">
      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</p>
      {!total && empty ? (
        <p className="mt-0.5 text-base font-semibold text-slate-400">{empty}</p>
      ) : (
        <p className="mt-0.5 text-base font-semibold tabular-nums text-slate-900">
          {value}
          <span className="text-xs font-medium text-slate-400"> / {total}</span>
        </p>
      )}
      {(total > 0 || !empty) && (
        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-slate-200">
          <div className="h-full rounded-full bg-teal-500" style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  )
}

function FeedbackView({ feedback }: { feedback: Feedback }) {
  const evidence = useMemo(() => new Map(feedback.evidence.map((e) => [e.id, e])), [feedback])
  const history = feedback.evidence.filter((e) => e.source === 'history')
  // Only the vitals the reviewer judged relevant for this presentation count.
  const vitals = feedback.review.relevant_vitals
    .map((v) => ({ ...v, item: evidence.get(v.evidence_id) }))
    .filter((v): v is typeof v & { item: Evidence } => v.item?.source === 'vital')
  const rank = rankText(feedback.true_diagnosis_rank)

  return (
    <div className="space-y-6">
      <div className="rounded-2xl bg-gradient-to-br from-teal-50 to-cyan-50 p-5 ring-1 ring-teal-100">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-teal-700">Diagnosis</p>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <p className="text-xl font-semibold tracking-tight text-slate-900">{feedback.diagnosis}</p>
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${rank.cls}`}>{rank.title}</span>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-slate-700">{feedback.review.summary}</p>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <Stat label="History uncovered" value={history.filter((e) => e.disclosed).length} total={history.length} />
          <Stat
            label="Relevant vitals checked"
            value={vitals.filter((v) => v.item.disclosed).length}
            total={vitals.length}
            empty="None needed"
          />
        </div>
      </div>

      <section>
        <Heading>Your differential</Heading>
        <div className="space-y-3">
          {feedback.review.hypotheses.map((h, i) => (
            <HypothesisCard key={i} rank={i + 1} review={h} evidence={evidence} />
          ))}
        </div>
      </section>

      {vitals.length > 0 && (
        <section>
          <Heading>Vitals that mattered</Heading>
          <ul className="space-y-2">
            {vitals.map((v) => (
              <li key={v.evidence_id} className="flex gap-2.5 rounded-xl bg-white px-3.5 py-3 ring-1 ring-slate-200/80">
                {v.item.disclosed ? (
                  <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Checked" />
                ) : (
                  <CircleHelp className="mt-0.5 size-4 shrink-0 text-amber-500" aria-label="Not checked" />
                )}
                <div>
                  <p className="text-sm font-medium text-slate-800">
                    {v.item.text}
                    <span className={`ml-2 text-[11px] font-medium ${v.item.disclosed ? 'text-emerald-600' : 'text-amber-600'}`}>
                      {v.item.disclosed ? 'Checked' : 'Not checked'}
                    </span>
                  </p>
                  {v.why && <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{v.why}</p>}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {feedback.review.worth_asking.length > 0 && (
        <section>
          <Heading>Worth asking next time</Heading>
          <ul className="space-y-2">
            {feedback.review.worth_asking.map((w) => (
              <li key={w.evidence_id} className="flex gap-2.5 rounded-xl bg-white px-3.5 py-3 ring-1 ring-slate-200/80">
                <Lightbulb className="mt-0.5 size-4 shrink-0 text-amber-500" />
                <div>
                  <p className="text-sm font-medium text-slate-800">{evidence.get(w.evidence_id)?.text ?? w.evidence_id}</p>
                  {w.why && <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{w.why}</p>}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {feedback.review_issues.length > 0 && (
        <p className="text-[11px] text-slate-400">
          Parts of this review could not be checked against the case and may be inaccurate.
        </p>
      )}
    </div>
  )
}

// --- Tile -----------------------------------------------------------------------------

type Tab = 'feedback' | 'conversation'

export function FeedbackTile({ sessionId, intake, initial, initialError }: {
  sessionId: string
  intake: PatientIntake
  initial: Feedback | null
  /** Set when the review failed right after the visit ended. */
  initialError: string | null
}) {
  const [feedback, setFeedback] = useState<Feedback | null>(initial)
  const [error, setError] = useState<string | null>(initialError)
  const [loading, setLoading] = useState(!initial && !initialError)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [tab, setTab] = useState<Tab>('feedback')

  useEffect(() => {
    void getSession(sessionId).then((s) => s && setMessages(s.messages))
    if (initial || initialError) return
    // Resumed an ended visit: load the stored feedback, if the review finished.
    getFeedback(sessionId)
      .then((f) => (f ? setFeedback(f) : setError('The review has not finished.')))
      .catch(() => setError('Could not load the feedback.'))
      .finally(() => setLoading(false))
  }, [sessionId, initial, initialError])

  async function retry() {
    setLoading(true)
    setError(null)
    try {
      setFeedback(await retryFeedback(sessionId))
    } catch (err) {
      setError(err instanceof ApiError ? err.message.replace(/ Try again: POST \/feedback\.$/, '') : 'Could not reach the server.')
    } finally {
      setLoading(false)
    }
  }

  const tabs = (
    <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-medium">
      {(['feedback', 'conversation'] as const).map((t) => (
        <button
          key={t}
          type="button"
          onClick={() => setTab(t)}
          className={`rounded-md px-2.5 py-1 capitalize transition ${
            tab === t ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          {t}
        </button>
      ))}
    </div>
  )

  const firstName = intake.name.split(' ')[0]

  return (
    <Tile title="Feedback" icon={GraduationCap} action={tabs}>
      <div className="scroll-thin flex-1 overflow-y-auto bg-slate-50/40 px-5 py-5">
        {tab === 'conversation' ? (
          <div className="space-y-4">
            {messages.length ? (
              messages.map((m, i) => <Bubble key={i} message={m} patientInitial={firstName[0]} />)
            ) : (
              <p className="py-10 text-center text-sm text-slate-400">No messages in this visit.</p>
            )}
          </div>
        ) : feedback ? (
          <FeedbackView feedback={feedback} />
        ) : loading ? (
          <div className="grid h-full place-items-center text-center">
            <div>
              <LoaderCircle className="mx-auto size-6 animate-spin text-teal-600" />
              <p className="mt-3 text-sm text-slate-500">Reviewing your assessment…</p>
            </div>
          </div>
        ) : (
          <div className="grid h-full place-items-center text-center">
            <div className="max-w-sm">
              <p className="font-semibold text-slate-900">No feedback yet</p>
              <p className="mt-1 text-sm text-slate-500">{error}</p>
              <button
                type="button"
                onClick={() => void retry()}
                className="mx-auto mt-4 flex items-center gap-2 rounded-xl bg-teal-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-teal-700"
              >
                <RotateCw className="size-4" />
                Review again
              </button>
            </div>
          </div>
        )}
      </div>
    </Tile>
  )
}
