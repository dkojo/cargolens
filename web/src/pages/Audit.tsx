import { useMutation, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Link2, ShieldCheck, ShieldX } from 'lucide-react'
import { Link } from 'react-router-dom'
import { PageHeader } from '../components/Shell'
import { Empty, Spinner } from '../components/ui'
import { api } from '../lib/api'

export default function AuditPage() {
  const log = useQuery({ queryKey: ['audit'], queryFn: api.audit })
  const verify = useMutation({ mutationFn: api.verify })
  return (
    <div className="pb-12">
      <PageHeader title="Audit trail" subtitle="Every view and decision, chained with SHA-256 hashes. Editing or deleting any past entry breaks the chain."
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
      <div className="mx-4 card overflow-x-auto md:mx-8">
        {log.isLoading ? <Spinner /> : !log.data?.length ? <Empty>No activity yet.</Empty> : (
          <table className="w-full text-sm">
            <thead><tr className="text-left">{['#', 'Time (UTC)', 'User', 'Action', 'Shipment', 'Note', 'Hash ← previous'].map((h) => <th key={h} className="label whitespace-nowrap px-4 py-2.5">{h}</th>)}</tr></thead>
            <tbody>
              {log.data.map((e) => (
                <tr key={e.id} className="border-t border-line">
                  <td className="num px-4 py-2.5 text-muted">{e.id}</td>
                  <td className="num whitespace-nowrap px-4 py-2.5 text-ink-2">{e.at.replace('T', ' ').slice(0, 19)}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink">{e.user} <span className="text-xs text-muted">({e.role})</span></td>
                  <td className="px-4 py-2.5"><span className={clsx('rounded px-1.5 py-0.5 text-xs font-semibold', e.action === 'viewed' ? 'bg-surface-2 text-muted' : 'bg-accent-soft text-accent')}>{e.action}</span></td>
                  <td className="px-4 py-2.5">
                    {e.shipment_id.startsWith('CL-')
                      ? <Link to={`/shipments/${e.shipment_id}`} className="font-mono text-xs text-accent hover:underline">{e.shipment_id}</Link>
                      : <span className="text-xs text-muted">Sign-in event</span>}
                  </td>
                  <td className="max-w-[220px] truncate px-4 py-2.5 text-ink-2" title={e.note}>{e.note || '–'}</td>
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
