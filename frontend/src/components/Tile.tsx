import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

interface TileProps {
  title: string
  icon: LucideIcon
  action?: ReactNode
  children: ReactNode
  className?: string
}

export function Tile({ title, icon: Icon, action, children, className = '' }: TileProps) {
  return (
    <section
      className={`flex min-h-0 flex-col overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-slate-200/80 ${className}`}
    >
      <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <span className="grid size-7 place-items-center rounded-lg bg-teal-50 text-teal-600">
            <Icon className="size-4" strokeWidth={2.2} />
          </span>
          <h2 className="text-sm font-semibold tracking-tight text-slate-900">{title}</h2>
        </div>
        {action}
      </header>
      {children}
    </section>
  )
}
