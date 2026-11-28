import {
  ClipboardList,
  Droplet,
  Gauge,
  HeartPulse,
  Pill,
  ShieldAlert,
  Thermometer,
  Wind,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import type { PatientIntake } from '../api'
import { Tile } from './Tile'

function initials(name: string) {
  return name
    .split(' ')
    .map((part) => part[0])
    .slice(0, 2)
    .join('')
    .toUpperCase()
}

function Vital({ icon: Icon, label, value, unit }: {
  icon: LucideIcon
  label: string
  value: string | number | null
  unit?: string
}) {
  return (
    <div className="rounded-xl bg-slate-50 px-3 py-2.5 ring-1 ring-slate-100">
      <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">
        <Icon className="size-3.5" />
        {label}
      </div>
      <div className="mt-1 text-base font-semibold tabular-nums text-slate-900">
        {value ?? '—'}
        {value != null && unit && <span className="ml-0.5 text-xs font-medium text-slate-500">{unit}</span>}
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
      {children}
    </div>
  )
}

function List({ items, icon: Icon }: { items: string[]; icon: LucideIcon }) {
  if (items.length === 0) return <p className="text-sm text-slate-400">None recorded</p>
  return (
    <ul className="space-y-1.5">
      {items.map((item) => (
        <li key={item} className="flex items-start gap-2 text-sm text-slate-700">
          <Icon className="mt-0.5 size-3.5 shrink-0 text-slate-400" />
          {item}
        </li>
      ))}
    </ul>
  )
}

export function PatientTile({ intake }: { intake: PatientIntake }) {
  const { vitals } = intake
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

        <Section title="Vitals">
          <div className="grid grid-cols-2 gap-2">
            <Vital icon={HeartPulse} label="Heart rate" value={vitals.heart_rate_bpm} unit="bpm" />
            <Vital icon={Gauge} label="Blood pr." value={vitals.blood_pressure} unit="mmHg" />
            <Vital icon={Thermometer} label="Temp" value={vitals.temperature_c} unit="°C" />
            <Vital icon={Wind} label="Resp. rate" value={vitals.respiratory_rate} unit="/min" />
            <Vital icon={Droplet} label="SpO₂" value={vitals.spo2_percent} unit="%" />
          </div>
        </Section>

        <Section title="Medical history">
          <List items={intake.past_medical_history} icon={ClipboardList} />
        </Section>

        <Section title="Medications">
          <List items={intake.medications} icon={Pill} />
        </Section>

        <Section title="Allergies">
          {intake.allergies.length === 0 ? (
            <p className="text-sm text-slate-400">No known allergies</p>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {intake.allergies.map((a) => (
                <span
                  key={a}
                  className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 ring-1 ring-rose-200"
                >
                  <ShieldAlert className="size-3" />
                  {a}
                </span>
              ))}
            </div>
          )}
        </Section>
      </div>
    </Tile>
  )
}
