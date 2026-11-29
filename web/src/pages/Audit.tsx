import { useMutation, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Link2, ShieldCheck, ShieldX } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHeader } from '../components/Shell'
import { Empty, Spinner } from '../components/ui'
import { api, type AuditDetail, type AuditRow } from '../lib/api'

const pct = (v?: number) => (v === undefined ? '?' : `${(v * 100).toFixed(1)}%`)
const auc = (v?: number) => (v === undefined ? '?' : v.toFixed(3))

/** Each gate check in words, with the figure it was judged on. */
const CHECK: Record<string, (d: AuditDetail) => string> = {
  auc: (d) => `ranking quality (AUC) ${auc(d.auc)}, baseline ${auc(d.baseline_auc)}`,
  detection: (d) => `caught at 20% inspected ${pct(d.detection_at_20pct)}, baseline ${pct(d.baseline_detection_at_20pct)}`,
  overlap: (d) => `top quarter shared with the baseline ${pct(d.top25_overlap)}`,
  bands: (d) => `rated high risk ${pct(d.high_share)}`,
  complete: () => 'scores missing for some shipments',
  sound: () => 'malformed scores',
}

function Subject({ e }: { e: AuditRow }) {
  if (e.shipment_id.startsWith('CL-'))
    return <Link to={`/shipments/${e.shipment_id}`} className="font-mono text-xs text-accent hover:underline">{e.shipment_id}</Link>
  if (e.shipment_id === '(model)')
    return <span className="whitespace-nowrap text-xs text-muted">Risk model <b className="text-ink">{e.detail.risk_model ?? '?'}</b></span>
  return <span className="text-xs text-muted">Sign-in event</span>
}

function Details({ e }: { e: AuditRow }) {
  const d = e.detail
  if (e.shipment_id === '(model)') {
    const checks = Object.entries(d.checks ?? {})
    const failed = checks.filter(([, ok]) => !ok)
    return (
      <div className="min-w-[260px] text-xs">
        {failed.length > 0 && <b className="text-crit">Failed: </b>}
        {(failed.length ? failed : checks).map(([k]) => CHECK[k]?.(d) ?? k).join('; ')}
        <div className="mt-0.5 text-muted">
          {d.n} shipments{d.simulated && ', synthetic ground truth'}
          {d.sha256 && <> · file <span className="font-mono" title={d.sha256}>{d.sha256.slice(0, 16)}…</span></>}
        </div>
      </div>
    )
  }
  return (
    <div className="max-w-[260px]">
      <div className="truncate" title={e.note}>{e.note || (d.risk_model ? '' : '–')}</div>
      {d.risk_model && <div className="text-xs text-muted">Model {d.risk_model}{d.risk_score !== undefined && ` · score ${d.risk_score} (${d.band})`}</div>}
    </div>
  )
}

export default function AuditPage() {
  const [modelsOnly, setModelsOnly] = useState(false)
  const log = useQuery({ queryKey: ['audit', modelsOnly], queryFn: () => api.audit(modelsOnly) })
  const verify = useMutation({ mutationFn: api.verify })
  return (
    <div className="pb-12">
      <PageHeader title="Audit trail" subtitle="Every view, decision and risk model verdict, chained with SHA-256 hashes. Editing or deleting any past entry breaks the chain."
        right={
          <button onClick={() => verify.mutate()} className="flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-ink hover:opacity-90">
            <Link2 size={15} />Verify chain integrity
          </button>
        } />
      {verify.data && (
        <div className={clsx('fade-in mx-4 mb-4 flex items-center gap-3 rounded-xl border p-4 text-sm md:mx-8', verify.data.valid ? 'border-good/40 bg-good/5' : 'border-crit/40 bg-crit/5')}>
          {verify.data.valid ? <ShieldCheck className="text-good" /> : <ShieldX className="text-crit" />}
          <div>
            <b className="text-ink">{verify.data.valid ? 'Chain intact.' : `Chain broken at entry #${verify.data.broken_at_id}.`}</b>{' '}
            <span className="text-ink-2">{verify.data.entries_checked} entries verified{verify.data.head ? ` · head ${verify.data.head.slice(0, 16)}…` : ''}</span>
          </div>
        </div>
      )}
      <label className="mx-4 mb-3 flex w-fit items-center gap-2 text-sm text-ink-2 md:mx-8">
        <input type="checkbox" checked={modelsOnly} onChange={(ev) => setModelsOnly(ev.target.checked)} />
        Risk model verdicts only
      </label>
      <div className="mx-4 card overflow-x-auto md:mx-8">
        {log.isLoading ? <Spinner /> : !log.data?.length ? <Empty>{modelsOnly ? 'No risk model has been evaluated yet.' : 'No activity yet.'}</Empty> : (
          <table className="w-full text-sm">
            <thead><tr className="text-left">{['#', 'Time (UTC)', 'User', 'Action', 'Subject', 'Details', 'Hash ← previous'].map((h) => <th key={h} className="label whitespace-nowrap px-4 py-2.5">{h}</th>)}</tr></thead>
            <tbody>
              {log.data.map((e) => (
                <tr key={e.id} className="border-t border-line">
                  <td className="num px-4 py-2.5 text-muted">{e.id}</td>
                  <td className="num whitespace-nowrap px-4 py-2.5 text-ink-2">{e.at.replace('T', ' ').slice(0, 19)}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink">{e.user} <span className="text-xs text-muted">({e.role})</span></td>
                  <td className="px-4 py-2.5"><span className={clsx('whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-semibold', e.action === 'viewed' ? 'bg-surface-2 text-muted' : e.action === 'model_rejected' ? 'bg-crit/10 text-crit' : 'bg-accent-soft text-accent')}>{e.action.replace('_', ' ')}</span></td>
                  <td className="px-4 py-2.5"><Subject e={e} /></td>
                  <td className="px-4 py-2.5 text-ink-2"><Details e={e} /></td>
                  <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] text-muted">{e.hash.slice(0, 10)} ← {e.prev_hash.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
