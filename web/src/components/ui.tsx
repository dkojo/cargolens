import clsx from 'clsx'
import { AlertOctagon, AlertTriangle, CheckCircle2, Circle, Clock, Info, PackageSearch, ShieldCheck, ShieldAlert, XCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Band, Severity, Status } from '../lib/api'
import { SOURCE_LABEL, STATUS_LABEL } from '../lib/format'

// Status colours are reserved for state and always ship with an icon + text label.
const BAND = {
  high: { label: 'High risk', cls: 'text-crit bg-crit/10 ring-crit/30', icon: AlertOctagon, ring: '#d03b3b' },
  medium: { label: 'Medium risk', cls: 'text-[#9a6a00] dark:text-warn bg-warn/15 ring-warn/40', icon: AlertTriangle, ring: '#fab219' },
  low: { label: 'Low risk', cls: 'text-[#067a06] dark:text-good bg-good/10 ring-good/30', icon: CheckCircle2, ring: '#0ca30c' },
} as const

export function BandPill({ band, compact = false }: { band: Band; compact?: boolean }) {
  const b = BAND[band]
  const Icon = b.icon
  return (
    <span className={clsx('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset whitespace-nowrap', b.cls)}>
      <Icon size={12} strokeWidth={2.5} aria-hidden />
      {compact ? b.label.split(' ')[0] : b.label}
    </span>
  )
}

const SEV = {
  high: { label: 'High', cls: 'text-crit', icon: AlertOctagon },
  medium: { label: 'Medium', cls: 'text-[#9a6a00] dark:text-warn', icon: AlertTriangle },
  low: { label: 'Low', cls: 'text-down', icon: Info },
  info: { label: 'Note', cls: 'text-muted', icon: Circle },
} as const

export function SeverityTag({ severity }: { severity: Severity }) {
  const s = SEV[severity]
  const Icon = s.icon
  return (
    <span className={clsx('inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wide', s.cls)}>
      <Icon size={13} strokeWidth={2.5} aria-hidden />{s.label}
    </span>
  )
}

export function severityColor(sev: Severity) {
  return sev === 'high' ? '#d03b3b' : sev === 'medium' ? '#fab219' : sev === 'low' ? '#2a78d6' : '#8a94a5'
}

export function SourceBadge({ source }: { source: string }) {
  return (
    <span className="inline-flex items-center rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-ink-2">
      {SOURCE_LABEL[source] ?? source}
    </span>
  )
}

const STATUS_ICON: Record<Status, typeof Clock> = {
  pending: Clock, cleared: ShieldCheck, inspect: PackageSearch, finding: ShieldAlert, inspected_clear: XCircle,
}

export function StatusPill({ status }: { status: Status }) {
  const Icon = STATUS_ICON[status]
  const cls = status === 'finding' ? 'text-crit' : status === 'pending' ? 'text-muted' : 'text-ink-2'
  return (
    <span className={clsx('inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap', cls)}>
      <Icon size={13} aria-hidden />{STATUS_LABEL[status]}
    </span>
  )
}

/** Circular risk gauge: arc length = score, colour = band (with the band label next to it elsewhere). */
export function RiskRing({ score, band, size = 44, stroke = 5, label = true }: { score: number; band: Band; size?: number; stroke?: number; label?: boolean }) {
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const frac = Math.max(0.02, Math.min(1, score / 100))
  return (
    <div className="relative inline-grid place-items-center" style={{ width: size, height: size }} aria-label={`Risk score ${score} of 100`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--line)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={BAND[band].ring} strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={`${c * frac} ${c}`} style={{ transition: 'stroke-dasharray .6s ease' }} />
      </svg>
      {label && <span className="absolute num font-bold text-ink" style={{ fontSize: size * 0.32 }}>{score}</span>}
    </div>
  )
}

export function Kpi({ label, value, sub, icon, tone }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: 'crit' | 'good' }) {
  return (
    <div className="card p-4 fade-in">
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        <span className={clsx('text-muted', tone === 'crit' && 'text-crit', tone === 'good' && 'text-good')}>{icon}</span>
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight num text-ink">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-muted">{sub}</div>}
    </div>
  )
}

export function CardHeader({ title, subtitle, right, icon }: { title: string; subtitle?: ReactNode; right?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
      <div className="flex items-start gap-2.5">
        {icon && <span className="mt-0.5 text-accent">{icon}</span>}
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
        </div>
      </div>
      {right}
    </div>
  )
}

export function Segmented<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5" role="radiogroup">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={clsx('rounded-md px-3 py-1 text-xs font-medium transition', value === o.value ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink')}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="grid place-items-center py-16 text-sm text-muted">{children}</div>
}

export function Spinner() {
  return <div className="grid place-items-center py-24"><div className="h-7 w-7 animate-spin rounded-full border-2 border-line border-t-accent" /></div>
}
