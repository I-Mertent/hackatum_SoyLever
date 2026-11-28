import {
  ClipboardList,
  Droplet,
  Gauge,
  HeartPulse,
  LoaderCircle,
  Stethoscope,
  Thermometer,
  Wind,
  type LucideIcon,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { checkVital, type PatientIntake, type VitalCheck, type VitalKind } from '../api'
import { Tile } from './Tile'

function initials(name: string) {
  return name
    .split(' ')
    .map((part) => part[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()
}

const VITALS: { kind: VitalKind; icon: LucideIcon; label: string; unit: string }[] = [
  { kind: 'heart_rate', icon: HeartPulse, label: 'Heart rate', unit: 'bpm' },
  { kind: 'blood_pressure', icon: Gauge, label: 'Blood pr.', unit: 'mmHg' },
  { kind: 'temperature', icon: Thermometer, label: 'Temp', unit: '°C' },
  { kind: 'respiratory_rate', icon: Wind, label: 'Resp. rate', unit: '/min' },
  { kind: 'spo2', icon: Droplet, label: 'SpO₂', unit: '%' },
]

function Vital({ icon: Icon, label, unit, check, loading, locked, onMeasure }: {
  icon: LucideIcon
  label: string
  unit: string
  check: VitalCheck | undefined
  loading: boolean
  locked: boolean
  onMeasure: () => void
}) {
  const heading = (
    <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">
      <Icon className="size-3.5" />
      {label}
    </div>
  )

  if (check) {
    return (
      <div className="rounded-xl bg-slate-50 px-3 py-2.5 ring-1 ring-slate-100">
        {heading}
        {check.value != null ? (
          <div className="mt-1 text-base font-semibold tabular-nums text-slate-900">
            {check.value}
            <span className="ml-0.5 text-xs font-medium text-slate-500">{unit}</span>
          </div>
        ) : (
          <div className="mt-1.5 text-sm text-slate-400">Not measured</div>
        )}
      </div>
    )
  }

  if (locked) {
    return (
      <div className="rounded-xl bg-white px-3 py-2.5 outline-1 -outline-offset-1 outline-slate-200 outline-dashed">
        {heading}
        <div className="mt-1.5 text-sm text-slate-400">Not checked</div>
      </div>
    )
  }

  return (
    <button
      type="button"
      onClick={onMeasure}
      disabled={loading}
      className="group rounded-xl bg-white px-3 py-2.5 text-left outline-1 -outline-offset-1 outline-slate-300 outline-dashed transition hover:bg-teal-50/60 hover:outline-teal-400 disabled:cursor-wait"
    >
      {heading}
      <div className="mt-1.5 flex items-center gap-1.5 text-sm font-medium text-teal-600 group-hover:text-teal-700">
        {loading ? <LoaderCircle className="size-3.5 animate-spin" /> : <Stethoscope className="size-3.5" />}
        {loading ? 'Measuring…' : 'Measure'}
      </div>
    </button>
  )
}

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
        {hint && <span className="text-[11px] text-slate-400">{hint}</span>}
      </div>
      {children}
    </div>
  )
}

export function PatientTile({ sessionId, intake, initialChecks, locked = false }: {
  sessionId: string
  intake: PatientIntake
  initialChecks: VitalCheck[]
  /** The visit has ended: no more measurements. */
  locked?: boolean
}) {
  const [checks, setChecks] = useState<VitalCheck[]>(initialChecks)
  const [pending, setPending] = useState<VitalKind[]>([])
  const [failed, setFailed] = useState(false)

  async function measure(kind: VitalKind) {
    setFailed(false)
    setPending((p) => [...p, kind])
    try {
      const check = await checkVital(sessionId, kind)
      setChecks((c) => (c.some((x) => x.kind === kind) ? c : [...c, check]))
    } catch {
      setFailed(true)
    } finally {
      setPending((p) => p.filter((k) => k !== kind))
    }
  }

  return (
    <Tile title="Patient" icon={ClipboardList}>
      <div className="scroll-thin flex-1 space-y-6 overflow-y-auto p-5">
        <div className="flex items-center gap-3.5">
          <div className="grid size-14 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-teal-500 to-cyan-600 text-lg font-semibold text-white shadow-sm">
            {initials(intake.name)}
          </div>
          <div className="min-w-0">
            <p className="truncate text-lg font-semibold tracking-tight text-slate-900">{intake.name}</p>
            <p className="text-sm text-slate-500">
              {intake.age} y · <span className="capitalize">{intake.sex}</span>
              {intake.occupation && <> · {intake.occupation}</>}
            </p>
          </div>
        </div>

        <div className="rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-amber-200/70">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-700">Reason for visit</p>
          <p className="mt-1 text-sm font-medium text-amber-950">{intake.reason_for_visit}</p>
        </div>

        <Section title="Vitals" hint={`${checks.length} of ${VITALS.length} checked`}>
          <div className="grid grid-cols-2 gap-2">
            {VITALS.map((v) => (
              <Vital
                key={v.kind}
                icon={v.icon}
                label={v.label}
                unit={v.unit}
                check={checks.find((c) => c.kind === v.kind)}
                loading={pending.includes(v.kind)}
                locked={locked}
                onMeasure={() => void measure(v.kind)}
              />
            ))}
          </div>
          {failed && <p className="mt-2 text-xs text-rose-600">Could not measure. Please try again.</p>}
        </Section>
      </div>
    </Tile>
  )
}
