import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertOctagon, ArrowUpRight, Boxes, Clock, Search, ShieldAlert } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PageHeader } from '../components/Shell'
import { BandPill, Empty, Kpi, RiskRing, Segmented, SeverityTag, Spinner, StatusPill } from '../components/ui'
import { api, type QueueItem } from '../lib/api'
import { REGIME_LABEL, signedPct } from '../lib/format'

type BandFilter = 'all' | 'high' | 'medium' | 'low'
type StatusFilter = 'pending' | 'decided' | 'all'

export default function Queue() {
  const nav = useNavigate()
  const [band, setBand] = useState<BandFilter>('all')
  const [status, setStatus] = useState<StatusFilter>('pending')
  const [regime, setRegime] = useState('')
  const [q, setQ] = useState('')

  const all = useQuery({ queryKey: ['queue', 'all'], queryFn: () => api.queue({ limit: '2000' }) })
  const params = {
    band: band === 'all' ? undefined : band,
    status: status === 'pending' ? 'pending' : status === 'decided' ? 'cleared,inspect,finding,inspected_clear' : undefined,
    regime: regime || undefined, q: q || undefined, limit: '2000',
  }
  const list = useQuery({ queryKey: ['queue', params], queryFn: () => api.queue(params) })

  const kpi = useMemo(() => {
    const items = all.data?.items ?? []
    return {
      total: items.length,
      high: items.filter((i) => i.band === 'high').length,
      pending: items.filter((i) => i.status === 'pending').length,
      pendingHigh: items.filter((i) => i.status === 'pending' && i.band === 'high').length,
      findings: items.filter((i) => i.status === 'finding').length,
      inspected: items.filter((i) => i.status === 'finding' || i.status === 'inspected_clear').length,
    }
  }, [all.data])

  return (
    <div className="pb-10">
      <PageHeader title="Risk queue" subtitle="Arrivals at Port Meridian ranked by risk. Open a shipment to see why it was ranked where it is." />
      <div className="grid grid-cols-2 gap-3 px-4 md:px-8 lg:grid-cols-4">
        <Kpi label="Arrivals in queue" value={kpi.total} sub="scanned and analysed" icon={<Boxes size={18} />} />
        <Kpi label="High risk" value={kpi.high} sub={`${kpi.pendingHigh} still awaiting a decision`} icon={<AlertOctagon size={18} />} tone="crit" />
        <Kpi label="Awaiting decision" value={kpi.pending} sub="clear or send to inspection" icon={<Clock size={18} />} />
        <Kpi label="Findings" value={kpi.findings} sub={kpi.inspected ? `${Math.round((kpi.findings / kpi.inspected) * 100)}% of inspections found something` : 'no inspections yet'} icon={<ShieldAlert size={18} />} />
      </div>

      <div className="mx-4 mt-5 card md:mx-8">
        <div className="flex flex-wrap items-center gap-3 border-b border-line p-3">
          <div className="relative min-w-[220px] flex-1">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search container, shipment, goods, origin…" aria-label="Search"
              className="w-full rounded-lg border border-line bg-surface-2 py-2 pl-9 pr-3 text-sm text-ink outline-none focus:border-accent" />
          </div>
          <Segmented value={band} onChange={setBand} options={[
            { value: 'all', label: 'All' }, { value: 'high', label: 'High' }, { value: 'medium', label: 'Medium' }, { value: 'low', label: 'Low' }]} />
          <Segmented value={status} onChange={setStatus} options={[
            { value: 'pending', label: 'Awaiting' }, { value: 'decided', label: 'Decided' }, { value: 'all', label: 'All' }]} />
          <select value={regime} onChange={(e) => setRegime(e.target.value)} aria-label="Customs regime"
            className="rounded-lg border border-line bg-surface-2 px-2.5 py-2 text-xs font-medium text-ink-2 outline-none">
            <option value="">All regimes</option>
            <option value="commercial_import">Commercial imports</option>
            <option value="personal_effects_relief">Personal effects</option>
          </select>
        </div>
        {list.isLoading ? <Spinner /> : !list.data?.items.length ? <Empty>No shipments match these filters.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left">
                  {['Risk', 'Container', 'Declared goods', 'Origin', 'Why it ranks here', 'Weight vs scan', 'Status', ''].map((h) => (
                    <th key={h} className="label whitespace-nowrap px-4 py-2.5 font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((s) => <Row key={s.id} s={s} onOpen={() => nav(`/shipments/${s.id}`)} />)}
              </tbody>
            </table>
            <div className="border-t border-line px-4 py-2.5 text-xs text-muted">{list.data.total} shipments</div>
          </div>
        )}
      </div>
    </div>
  )
}

function Row({ s, onOpen }: { s: QueueItem; onOpen: () => void }) {
  const w = s.weight_diff_pct
  return (
    <tr onClick={onOpen} onKeyDown={(e) => e.key === 'Enter' && onOpen()} tabIndex={0}
      className="group cursor-pointer border-t border-line transition hover:bg-surface-2 focus:bg-surface-2 focus:outline-none">
      <td className="px-4 py-3">
        <div className="flex items-center gap-2.5"><RiskRing score={s.risk_score} band={s.band} size={38} stroke={4} /><BandPill band={s.band} compact /></div>
      </td>
      <td className="px-4 py-3">
        <div className="font-mono text-[13px] font-semibold text-ink">{s.container_id}</div>
        <div className="text-xs text-muted">{s.id} · {s.arrival_date}</div>
      </td>
      <td className="max-w-[280px] px-4 py-3">
        <div className="truncate text-ink-2" title={s.declared}>{s.declared}</div>
        {s.regime !== 'commercial_import' && (
          <span className="mt-0.5 inline-block rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">{REGIME_LABEL[s.regime]}</span>
        )}
      </td>
      <td className="whitespace-nowrap px-4 py-3 text-ink-2">{s.origin}</td>
      <td className="px-4 py-3">
        {s.flags.length === 0 ? <span className="text-xs text-muted">No mismatch flags</span> : (
          <div className="flex flex-col gap-1">
            {s.flags.slice(0, 2).map((f) => (
              <div key={f.code} className="flex items-center gap-2 whitespace-nowrap">
                <SeverityTag severity={f.severity} /><span className="text-xs text-ink-2">{f.title}</span>
              </div>
            ))}
            {s.n_flags > 2 && <span className="text-[11px] text-muted">+{s.n_flags - 2} more</span>}
          </div>
        )}
      </td>
      <td className="whitespace-nowrap px-4 py-3">
        <span className={clsx('num text-sm font-semibold', Math.abs(w) < 10 ? 'text-muted' : w > 0 ? 'text-crit' : 'text-down')}>{signedPct(w)}</span>
        <div className="text-[11px] text-muted">{Math.round(s.declared_kg).toLocaleString()} kg declared</div>
      </td>
      <td className="px-4 py-3"><StatusPill status={s.status} /></td>
      <td className="px-3 py-3 text-muted"><ArrowUpRight size={16} className="opacity-0 transition group-hover:opacity-100" /></td>
    </tr>
  )
}
