import clsx from 'clsx'
import { BadgeCheck, Building2, ChevronDown, Crosshair, User as UserIcon } from 'lucide-react'
import { useState } from 'react'
import type { Factor, Flag, Meta, ShipmentDetail, Trader } from '../lib/api'
import { kg, usd } from '../lib/format'
import { SeverityTag, SourceBadge, severityColor } from './ui'

// ------------------------------------------------------------------ reason cards
export function FlagCard({ flag, active, onHover, onPin, pinned }: {
  flag: Flag; active: boolean; pinned: boolean; onHover: (f: Flag | null) => void; onPin: (f: Flag) => void
}) {
  const [open, setOpen] = useState(false)
  const ev = Object.entries(flag.evidence).filter(([, v]) => v !== null && typeof v !== 'object')
  const color = severityColor(flag.severity)
  return (
    <div onMouseEnter={() => onHover(flag)} onMouseLeave={() => onHover(null)}
      className={clsx('relative rounded-xl border bg-surface p-4 transition', active ? 'border-transparent shadow-md' : 'border-line')}
      style={active ? { boxShadow: `0 0 0 1.5px ${color}, 0 4px 14px rgb(0 0 0 / .06)` } : undefined}>
      <span className="absolute inset-y-3 left-0 w-1 rounded-r-full" style={{ background: color }} aria-hidden />
      <div className="flex flex-wrap items-center gap-2">
        <SeverityTag severity={flag.severity} />
        <span className="text-sm font-semibold text-ink">{flag.title}</span>
        <span className="ml-auto flex items-center gap-1.5">
          <SourceBadge source={flag.source} />
          {flag.regions.length > 0 && (
            <button onClick={() => onPin(flag)} aria-pressed={pinned} title="Keep this region highlighted on the scan"
              className={clsx('grid h-6 w-6 place-items-center rounded-md border', pinned ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink')}>
              <Crosshair size={13} />
            </button>
          )}
        </span>
      </div>
      <p className="mt-2 text-[13.5px] leading-relaxed text-ink-2">{flag.explanation}</p>
      {ev.length > 0 && (
        <>
          <button onClick={() => setOpen(!open)} className="mt-2 flex items-center gap-1 text-xs font-medium text-accent">
            <ChevronDown size={14} className={clsx('transition', open && 'rotate-180')} />{open ? 'Hide' : 'Show'} the numbers
          </button>
          {open && (
            <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-lg bg-surface-2 p-3 text-xs sm:grid-cols-3">
              {ev.map(([k, v]) => (
                <div key={k}>
                  <dt className="text-muted">{k.replace(/_/g, ' ')}</dt>
                  <dd className="num font-medium text-ink">{typeof v === 'number' ? v.toLocaleString() : String(v)}</dd>
                </div>
              ))}
            </dl>
          )}
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ physics weight check
export function WeightCheck({ s }: { s: ShipmentDetail }) {
  const e = s.analysis.weight.evidence
  const declared = e.declared_kg, est = e.scan_estimate_kg
  const tol = e.tolerance_pct_1sd / 100
  const max = Math.max(declared * (1 + 2.5 * tol), est) * 1.08
  const x = (v: number) => `${(v / max) * 100}%`
  const lo = declared * (1 - 2.5 * tol), hi = declared * (1 + 2.5 * tol)
  const outside = est > hi || est < lo
  return (
    <div className="p-5">
      <div className="flex items-baseline justify-between">
        <div>
          <div className="text-2xl font-bold num text-ink">{e.difference_pct > 0 ? '+' : ''}{e.difference_pct}%</div>
          <div className="text-xs text-muted">scan weight vs declared ({e.z_score > 0 ? '+' : ''}{e.z_score} sigma)</div>
        </div>
        <span className={clsx('rounded-full px-2 py-0.5 text-xs font-semibold', outside ? 'bg-crit/10 text-crit' : 'bg-good/10 text-[#067a06] dark:text-good')}>
          {outside ? 'Outside normal tolerance' : 'Within normal tolerance'}
        </span>
      </div>
      <div className="relative mt-5 h-16">
        <div className="absolute inset-x-0 top-7 h-2 rounded-full bg-surface-2" />
        <div className="absolute top-6 h-4 rounded bg-good/15 ring-1 ring-inset ring-good/30" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})` }} title="Normal tolerance (±2.5 sigma)" />
        <Marker at={x(declared)} label="Declared" value={kg(declared)} color="var(--ink-2)" top />
        <Marker at={x(est)} label="Scan (physics)" value={kg(est)} color={outside ? '#d03b3b' : '#2a78d6'} />
      </div>
      <p className="mt-3 text-xs leading-relaxed text-muted">
        Estimated from X-ray attenuation alone (Beer-Lambert), with no AI involved. Normal error is ±{e.tolerance_pct_1sd}% (1 sigma);
        the green band is ±2.5 sigma.{s.analysis.weight.lower_bound && ' Part of the load is too dense to see through, so the scan figure is a lower bound.'}
      </p>
    </div>
  )
}

function Marker({ at, label, value, color, top }: { at: string; label: string; value: string; color: string; top?: boolean }) {
  return (
    <div className="absolute -translate-x-1/2" style={{ left: at, top: top ? 0 : 22 }}>
      {top ? (
        <div className="flex flex-col items-center">
          <span className="whitespace-nowrap text-[11px] text-muted">{label} <b className="num text-ink">{value}</b></span>
          <span className="h-4 w-0.5" style={{ background: color }} />
        </div>
      ) : (
        <div className="flex flex-col items-center">
          <span className="h-4 w-0.5" style={{ background: color }} />
          <span className="h-2.5 w-2.5 -mt-0.5 rounded-full ring-2 ring-surface" style={{ background: color }} />
          <span className="whitespace-nowrap text-[11px] text-muted">{label} <b className="num text-ink">{value}</b></span>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ declared vs scanned goods
export function CompositionCompare({ s, meta }: { s: ShipmentDetail; meta: Meta }) {
  const declared = s.analysis.declaration.declared_category_share
  const scan = s.analysis.scan.composition_by_mass
  const cats = Array.from(new Set([...Object.keys(declared), ...Object.keys(scan)]))
    .filter((c) => (declared[c] ?? 0) > 0.005 || (scan[c] ?? 0) > 0.01)
    .sort((a, b) => Math.max(declared[b] ?? 0, scan[b] ?? 0) - Math.max(declared[a] ?? 0, scan[a] ?? 0))
  return (
    <div className="p-5">
      <div className="mb-3 flex items-center gap-4 text-xs text-muted">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm border border-ink-2/50" />Declared (share of weight)</span>
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-ink-2/60" />Seen in scan (share of mass)</span>
      </div>
      <div className="space-y-3.5">
        {cats.map((c) => {
          const d = declared[c] ?? 0, sc = scan[c] ?? 0
          const color = meta.categories[c]?.color ?? '#8f8d86'
          return (
            <div key={c}>
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 font-medium text-ink"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />{meta.categories[c]?.label ?? c}</span>
                <span className="num text-muted">declared <b className="text-ink-2">{Math.round(d * 100)}%</b> · scan <b className="text-ink-2">{Math.round(sc * 100)}%</b></span>
              </div>
              <div className="space-y-[3px]">
                <div className="h-2 rounded-r bg-surface-2"><div className="h-2 rounded-r border border-ink-2/50" style={{ width: `${d * 100}%` }} /></div>
                <div className="h-2 rounded-r bg-surface-2"><div className="h-2 rounded-r" style={{ width: `${sc * 100}%`, background: color }} /></div>
              </div>
            </div>
          )
        })}
      </div>
      <p className="mt-4 text-xs text-muted">Scan shares come from the AI goods map, weighted by the physics mass estimate. Model confidence on this scan: {Math.round(s.analysis.scan.goods_confidence * 100)}%.</p>
    </div>
  )
}

// ------------------------------------------------------------------ risk factors (SHAP)
export function RiskFactors({ factors, probability }: { factors: Factor[]; probability: number }) {
  const max = Math.max(...factors.map((f) => Math.abs(f.contribution)), 0.01)
  return (
    <div className="p-5">
      <div className="mb-3 flex items-center gap-4 text-xs text-muted">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-up" />Raises risk</span>
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 rounded-sm bg-down" />Lowers risk</span>
      </div>
      <ul className="space-y-2.5">
        {factors.map((f) => {
          const w = (Math.abs(f.contribution) / max) * 50
          const up = f.contribution > 0
          return (
            <li key={f.feature} className="text-xs">
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-ink">{f.label}</span>
                <span className="num shrink-0 font-medium text-ink-2">{f.value}</span>
              </div>
              <div className="relative mt-1 h-2 rounded bg-surface-2">
                <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line" />
                <span className="absolute top-0 h-2 rounded" style={{ background: up ? 'var(--color-up)' : 'var(--color-down)', width: `${w}%`, left: up ? '50%' : `${50 - w}%` }} />
              </div>
            </li>
          )
        })}
      </ul>
      <p className="mt-4 text-xs leading-relaxed text-muted">
        Exact contributions from the risk model (TreeSHAP); they add up to the score. Model probability {(probability * 100).toFixed(1)}%.
        The model is constrained so stronger evidence can never lower the risk.
      </p>
    </div>
  )
}

// ------------------------------------------------------------------ traders
export function TraderCard({ t, role }: { t: Trader; role: string }) {
  const individual = t.kind === 'individual'
  const Icon = individual ? UserIcon : Building2
  return (
    <div className="rounded-xl border border-line p-4">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-surface-2 text-ink-2"><Icon size={17} /></span>
        <div className="min-w-0">
          <div className="label">{role}</div>
          <div className="truncate text-sm font-semibold text-ink">{t.name}</div>
          <div className="text-xs text-muted">{t.trader_id} · {t.country}</div>
        </div>
        {t.aeo_certified && <span className="ml-auto flex items-center gap-1 rounded-full bg-good/10 px-2 py-0.5 text-[11px] font-semibold text-[#067a06] dark:text-good"><BadgeCheck size={12} />AEO</span>}
      </div>
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
        {individual ? (
          <>
            <Stat k="Relief claims (12 mo)" v={t.personal_declarations_12m} warn={t.personal_declarations_12m >= 3} />
            <Stat k="Inspected" v={t.prior_inspections} />
            <Stat k="Findings" v={t.prior_findings} warn={t.prior_findings > 0} />
          </>
        ) : (
          <>
            <Stat k="Years trading" v={t.years_trading} />
            <Stat k="Inspected" v={`${t.prior_inspections}/${t.prior_shipments}`} />
            <Stat k="Findings" v={t.prior_findings} warn={t.prior_findings > 0} />
          </>
        )}
      </dl>
    </div>
  )
}

function Stat({ k, v, warn }: { k: string; v: number | string; warn?: boolean }) {
  return (
    <div className="rounded-lg bg-surface-2 px-2.5 py-2">
      <dt className="text-[10.5px] leading-tight text-muted">{k}</dt>
      <dd className={clsx('num mt-0.5 text-sm font-semibold', warn ? 'text-crit' : 'text-ink')}>{v}</dd>
    </div>
  )
}

// ------------------------------------------------------------------ declaration
export function DeclarationTable({ s }: { s: ShipmentDetail }) {
  const d = s.record.declaration
  const enriched = s.analysis.declaration.items
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="text-left">{['#', 'HS code', 'Description', 'Packages', 'Gross weight', 'Value', 'Duty'].map((h) => <th key={h} className="label whitespace-nowrap px-4 py-2">{h}</th>)}</tr></thead>
        <tbody>
          {d.items.map((it, i) => {
            const e = enriched[i]
            return (
              <tr key={it.line} className="border-t border-line align-top">
                <td className="px-4 py-2.5 text-muted">{it.line}</td>
                <td className="px-4 py-2.5 font-mono text-[13px] font-semibold text-ink">{it.hs_code}</td>
                <td className="px-4 py-2.5 text-ink-2">{it.description}{e?.category_label && <div className="text-[11px] text-muted">{e.category_label}</div>}</td>
                <td className="num px-4 py-2.5 text-ink-2">{it.packages} <span className="text-muted">{it.package_type}s</span></td>
                <td className="num whitespace-nowrap px-4 py-2.5 text-ink-2">{kg(it.gross_weight_kg)}</td>
                <td className="num whitespace-nowrap px-4 py-2.5 text-ink-2">{usd(it.customs_value_usd)}
                  {e?.value_per_kg !== undefined && <div className="text-[11px] text-muted">${e.value_per_kg}/kg (typ. ${e.typical_value_per_kg?.[0]}–{e.typical_value_per_kg?.[1]})</div>}</td>
                <td className="num px-4 py-2.5 text-ink-2">{e?.duty_pct ?? '–'}%</td>
              </tr>
            )
          })}
        </tbody>
        <tfoot>
          <tr className="border-t border-line bg-surface-2/60 text-xs">
            <td className="px-4 py-2.5 text-muted" colSpan={3}>Totals · duty declared {usd(d.total_declared_duty_usd ?? 0)}</td>
            <td className="num px-4 py-2.5 font-semibold text-ink">{d.total_packages}</td>
            <td className="num px-4 py-2.5 font-semibold text-ink">{kg(d.total_gross_weight_kg)}</td>
            <td className="num px-4 py-2.5 font-semibold text-ink" colSpan={2}>{usd(d.total_customs_value_usd)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}
