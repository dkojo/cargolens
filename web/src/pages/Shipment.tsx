import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowLeft, Brain, CheckCircle2, FileText, Fingerprint, History, MapPin, PackageSearch, Scale, ScanLine, ShieldCheck, Ship, Users } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CompositionCompare, DeclarationTable, FlagCard, RiskFactors, TraderCard, WeightCheck } from '../components/Evidence'
import { ScanViewer } from '../components/ScanViewer'
import { BandPill, CardHeader, RiskRing, Spinner, StatusPill, severityColor } from '../components/ui'
import { api, type Flag, type Outcome } from '../lib/api'
import { useAuth } from '../lib/auth'
import { IRREGULARITY_LABEL, REGIME_LABEL, timeAgo, usd } from '../lib/format'

export default function ShipmentPage() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const { user } = useAuth()
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta, staleTime: Infinity })
  const q = useQuery({ queryKey: ['shipment', id], queryFn: () => api.shipment(id) })
  const [hover, setHover] = useState<Flag | null>(null)
  const [pinned, setPinned] = useState<Flag | null>(null)
  const [note, setNote] = useState('')
  const [outcome, setOutcome] = useState<Outcome | null>(null)

  const decide = useMutation({
    mutationFn: (action: 'clear' | 'inspect') => api.decide(id, action, note, q.data!.risk_model),
    onSuccess: (r) => {
      setOutcome(r.outcome)
      qc.invalidateQueries({ queryKey: ['shipment', id] })
      qc.invalidateQueries({ queryKey: ['queue'] })
    },
  })

  if (q.isLoading || meta.isLoading) return <Spinner />
  if (q.error || !q.data || !meta.data) return <div className="p-8 text-sm text-crit">Could not load this shipment.</div>
  const s = q.data
  const d = s.record.declaration
  const flags = s.analysis.flags
  const main = flags.filter((f) => f.severity !== 'info')
  const notes = flags.filter((f) => f.severity === 'info')
  const active = hover ?? pinned
  const pastOutcome = (s.history.find((h) => h.payload?.outcome)?.payload?.outcome as Outcome | undefined) ?? null
  const shownOutcome = outcome ?? pastOutcome
  const canDecide = (user?.role === 'officer' || user?.role === 'supervisor') && s.status === 'pending'

  return (
    <div className="pb-12">
      {/* Header */}
      <div className="border-b border-line bg-surface px-4 py-5 md:px-8">
        <Link to="/" className="inline-flex items-center gap-1.5 text-xs font-medium text-muted hover:text-ink"><ArrowLeft size={14} />Risk queue</Link>
        <div className="mt-3 flex flex-wrap items-center gap-x-8 gap-y-4">
          <div className="flex items-center gap-4">
            <RiskRing score={s.risk_score} band={s.band} size={72} stroke={7} />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-mono text-xl font-bold tracking-tight text-ink md:text-2xl">{s.container_id}</h1>
                <BandPill band={s.band} />
              </div>
              <div className="mt-1 text-sm text-muted">
                Ranked <b className="text-ink-2">#{s.rank}</b> of {s.of} · {s.id} · {d.declaration_id}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-ink-2">
            <span className="flex items-center gap-1.5"><MapPin size={15} className="text-muted" />{d.origin_country} ({d.port_of_loading}) → {d.port_of_discharge}</span>
            <span className="flex items-center gap-1.5"><Ship size={15} className="text-muted" />{d.transshipment_ports.length ? `via ${d.transshipment_ports.join(', ')}` : 'Direct'}</span>
            <span className="flex items-center gap-1.5"><FileText size={15} className="text-muted" />{REGIME_LABEL[d.regime] ?? d.regime} · arrived {d.arrival_date}</span>
          </div>
          <div className="ml-auto"><StatusPill status={s.status} /></div>
        </div>
      </div>

      {/* The scan is the primary evidence, so it gets the full page width. */}
      <section className="card mx-4 mt-5 overflow-hidden md:mx-8">
        <CardHeader icon={<ScanLine size={16} />} title="X-ray scan"
          subtitle="The AI goods map labels every pixel. Hover a reason below to see the region it refers to." />
        <ScanViewer shipment={s} meta={meta.data} highlight={active?.regions ?? []}
          highlightColor={active ? severityColor(active.severity) : '#2a78d6'} revealBox={shownOutcome?.concealment_bbox ?? null} />
      </section>

      <div className="grid gap-5 px-4 pt-5 md:px-8 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-5">
          <section>
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink">
              Why this shipment ranks here
              <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs font-medium text-muted">{main.length} finding{main.length === 1 ? '' : 's'}</span>
            </h2>
            {main.length === 0 ? (
              <div className="card flex items-center gap-3 p-5 text-sm text-ink-2">
                <CheckCircle2 className="text-good" size={20} />The scan, the weight and the paperwork agree. No mismatch flags.
              </div>
            ) : (
              <div className="space-y-3">
                {main.map((f) => (
                  <FlagCard key={f.code + f.title} flag={f} active={active === f} pinned={pinned === f} onHover={setHover}
                    onPin={(x) => setPinned(pinned === x ? null : x)} />
                ))}
              </div>
            )}
            {notes.length > 0 && (
              <div className="mt-3 rounded-xl border border-dashed border-line p-4">
                <div className="label mb-2">Context notes</div>
                <ul className="space-y-1.5 text-[13px] text-ink-2">{notes.map((f) => <li key={f.code}><b className="font-semibold text-ink">{f.title}.</b> {f.explanation}</li>)}</ul>
              </div>
            )}
          </section>

          <div className="grid gap-5 lg:grid-cols-2">
            <section className="card"><CardHeader icon={<Scale size={16} />} title="Weight check" subtitle="Physics, independent of the AI" /><WeightCheck s={s} /></section>
            <section className="card"><CardHeader icon={<PackageSearch size={16} />} title="Declared vs seen in scan" subtitle="Goods by share of the load" /><CompositionCompare s={s} meta={meta.data} /></section>
          </div>

          <section className="card overflow-hidden">
            <CardHeader icon={<FileText size={16} />} title="Declaration" subtitle={`${d.items.length} line${d.items.length === 1 ? '' : 's'} · ${d.container_id} · 40 ft dry`} />
            <DeclarationTable s={s} />
          </section>
        </div>

        <aside className="space-y-5">
          <section className="card">
            <CardHeader icon={<ShieldCheck size={16} />} title="Decision" subtitle={canDecide ? 'Your decision is sealed in the audit trail.' : 'Recorded decision'} />
            <div className="p-5">
              {canDecide ? (
                <>
                  <label className="label" htmlFor="note">Note (optional)</label>
                  <textarea id="note" value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000}
                    placeholder="e.g. Agree with goods mismatch; request devanning at bay 4"
                    className="mt-1.5 w-full resize-none rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-ink outline-none focus:border-accent" />
                  <div className="mt-3 grid grid-cols-2 gap-2">
                    <button disabled={decide.isPending} onClick={() => decide.mutate('clear')}
                      className="rounded-lg border border-line bg-surface px-3 py-2.5 text-sm font-semibold text-ink-2 transition hover:bg-surface-2 disabled:opacity-50">
                      Clear &amp; release
                    </button>
                    <button disabled={decide.isPending} onClick={() => decide.mutate('inspect')}
                      className="flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-2.5 text-sm font-semibold text-accent-ink transition hover:opacity-90 disabled:opacity-50">
                      <PackageSearch size={15} />Inspect
                    </button>
                  </div>
                  {decide.error && <p className="mt-2 text-xs text-crit">{(decide.error as Error).message}</p>}
                </>
              ) : (
                <StatusPill status={s.status} />
              )}
              {shownOutcome && <OutcomeCard o={shownOutcome} />}
            </div>
          </section>

          <section className="card">
            <CardHeader icon={<Brain size={16} />} title="Risk score breakdown" subtitle={`Score ${s.risk_score}/100 · what pushed it up or down · model ${s.risk_model}`} />
            <RiskFactors factors={s.risk.top_factors} probability={s.risk.probability} />
          </section>

          <section className="card">
            <CardHeader icon={<Users size={16} />} title="Who is shipping" />
            <div className="space-y-3 p-4">
              <TraderCard t={s.record.shipper} role="Shipper" />
              <TraderCard t={s.record.consignee} role={s.record.consignee.kind === 'individual' ? 'Importer (private)' : 'Consignee'} />
            </div>
          </section>

          <section className="card">
            <CardHeader icon={<History size={16} />} title="Activity" subtitle="From the hash-chained audit trail" />
            <ol className="space-y-3 p-5">
              {s.history.slice().reverse().slice(0, 8).map((h) => (
                <li key={h.id} className="flex gap-3 text-xs">
                  <span className={clsx('mt-1 h-2 w-2 shrink-0 rounded-full', h.action === 'viewed' ? 'bg-line' : 'bg-accent')} />
                  <div className="min-w-0 flex-1">
                    <div className="text-ink"><b className="font-semibold">{h.user}</b> {h.action === 'viewed' ? 'viewed the evidence' : h.action === 'clear' ? 'cleared the shipment' : 'sent it to inspection'}</div>
                    {h.note && <div className="mt-0.5 text-ink-2">“{h.note}”</div>}
                    <div className="mt-0.5 flex items-center gap-1 text-muted">{timeAgo(h.at)} · <Fingerprint size={11} /><span className="font-mono">{h.hash}</span></div>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </aside>
      </div>
    </div>
  )
}

function OutcomeCard({ o }: { o: Outcome }) {
  return (
    <div className={clsx('fade-in mt-4 rounded-xl border p-4', o.finding ? 'border-crit/40 bg-crit/5' : 'border-good/40 bg-good/5')}>
      <div className="flex items-center justify-between">
        <span className={clsx('text-sm font-bold', o.finding ? 'text-crit' : 'text-[#067a06] dark:text-good')}>
          {o.finding ? `Finding: ${IRREGULARITY_LABEL[o.irregularity_type] ?? o.irregularity_type}` : 'Inspection found nothing'}
        </span>
        {o.simulated && <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">Simulated</span>}
      </div>
      <p className="mt-1.5 text-[13px] leading-relaxed text-ink-2">{o.explanation}</p>
      {o.finding && (
        <div className="mt-2 text-xs text-muted">
          {o.prohibited_goods ? 'Prohibited / concealed goods: seizure case.' : <>Revenue at stake: <b className="num text-ink">{usd(o.revenue_at_risk_usd)}</b></>}
        </div>
      )}
      {o.simulated && <p className="mt-2 text-[11px] text-muted">Outcome taken from the synthetic ground truth, standing in for a physical examination.</p>}
    </div>
  )
}
