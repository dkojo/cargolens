import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Brain, FileSearch, Gauge, Layers, Scale, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { PageHeader } from '../components/Shell'
import { api } from '../lib/api'
import { IRREGULARITY_LABEL } from '../lib/format'

function Step({ icon, title, kind, children }: { icon: ReactNode; title: string; kind: string; children: ReactNode }) {
  return (
    <div className="card flex-1 p-5">
      <div className="flex items-center gap-2.5">
        <span className="grid h-9 w-9 place-items-center rounded-lg bg-accent-soft text-accent">{icon}</span>
        <div>
          <div className="text-sm font-semibold text-ink">{title}</div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">{kind}</div>
        </div>
      </div>
      <p className="mt-3 text-[13px] leading-relaxed text-ink-2">{children}</p>
    </div>
  )
}

export default function HowItWorks() {
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta, staleTime: Infinity })
  const mc = meta.data?.model_card
  return (
    <div className="pb-12">
      <PageHeader title="How CargoLens decides" subtitle="Five components, each producing evidence an officer can check. No single black box." />
      <div className="space-y-5 px-4 md:px-8">
        <div className="flex flex-col items-stretch gap-3 lg:flex-row">
          <Step icon={<FileSearch size={18} />} title="Read the declaration" kind="Rules · tariff">
            Maps each HS code to its goods and duty rate, checks the description matches the code, flags implausible value per kg,
            and notes repeated personal-effects claims.
          </Step>
          <ArrowRight className="mx-auto hidden shrink-0 self-center text-muted lg:block" />
          <Step icon={<Scale size={18} />} title="Weigh it from the scan" kind="Physics · no AI">
            X-ray attenuation is proportional to mass (Beer-Lambert), so the scan carries its own weight estimate with a measured ±5% error.
          </Step>
          <ArrowRight className="mx-auto hidden shrink-0 self-center text-muted lg:block" />
          <Step icon={<Layers size={18} />} title="Map the goods" kind="AI · segmentation">
            A U-Net labels every pixel as one of 9 goods types or possible concealment. The coloured map you see is the model's actual output, not an afterthought.
          </Step>
        </div>
        <div className="flex flex-col items-stretch gap-3 lg:flex-row">
          <Step icon={<ShieldCheck size={18} />} title="Compare and explain" kind="Rules over evidence">
            The mismatch engine turns gaps between paperwork and scan into reason cards, each with its numbers and the scan region it refers to.
          </Step>
          <ArrowRight className="mx-auto hidden shrink-0 self-center text-muted lg:block" />
          <Step icon={<Brain size={18} />} title="Rank by risk" kind="AI · gradient boosting">
            Combines all evidence with trader and route history into a 0–100 score. Every score comes with the exact factors that drove it, and stronger evidence can never lower it.
          </Step>
          <ArrowRight className="mx-auto hidden shrink-0 self-center text-muted lg:block" />
          <Step icon={<Gauge size={18} />} title="Officer decides" kind="Human in the loop">
            The system recommends; officers decide. Every view and decision is sealed in a hash-chained audit trail.
          </Step>
        </div>

        {mc && (
          <section className="card p-5">
            <h2 className="text-sm font-semibold text-ink">Held-out test results ({mc.test_n} shipments never seen in training)</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl bg-surface-2 p-4"><div className="label">Ranking quality (AUC)</div><div className="mt-1 text-2xl font-bold num">{mc.auc.toFixed(3)}</div></div>
              <div className="rounded-xl bg-surface-2 p-4"><div className="label">Inspect to catch 90%</div><div className="mt-1 text-2xl font-bold num">{(mc.budget_for_90pct_at_2pct * 100).toFixed(1)}%</div><div className="text-xs text-muted">at 2% irregularity rate</div></div>
              <div className="rounded-xl bg-surface-2 p-4"><div className="label">Same, trader data only</div><div className="mt-1 text-2xl font-bold num">{(mc.context_only_budget_for_90pct_at_2pct * 100).toFixed(0)}%</div><div className="text-xs text-muted">today's manifest-style targeting</div></div>
              <div className="rounded-xl bg-surface-2 p-4"><div className="label">Average precision</div><div className="mt-1 text-2xl font-bold num">{mc.average_precision.toFixed(3)}</div></div>
            </div>
            <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-muted">Does the right reason fire?</h3>
            <ul className="mt-2 grid gap-x-8 gap-y-2 sm:grid-cols-2">
              {Object.entries(mc.right_flag_fires).map(([k, v]) => (
                <li key={k} className="flex items-center gap-3 text-sm">
                  <span className="w-56 text-ink-2">{IRREGULARITY_LABEL[k] ?? k}</span>
                  <span className="h-2 flex-1 rounded bg-surface-2"><span className="block h-2 rounded bg-[#2a78d6]" style={{ width: `${v * 100}%` }} /></span>
                  <span className="num w-12 text-right font-semibold text-ink">{Math.round(v * 100)}%</span>
                </li>
              ))}
            </ul>
            <p className="mt-4 rounded-lg bg-surface-2 p-3 text-xs leading-relaxed text-muted">
              {meta.data && meta.data.risk_model !== 'baseline' && <>These figures describe the baseline risk model; the ranking now comes from release <b className="text-ink-2">{meta.data.risk_model}</b>. </>}
              <b className="text-ink-2">Read these as upper bounds.</b> The data is synthetic and cleaner than real cargo scans. The figures show the method works end to end; a stress test with harder data and, later, real scans are needed before any operational claim.
            </p>
          </section>
        )}
      </div>
    </div>
  )
}
