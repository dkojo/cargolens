import { useQuery } from '@tanstack/react-query'
import { AlertOctagon, Boxes, Coins, Crosshair, FlaskConical } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, LabelList } from 'recharts'
import { PageHeader } from '../components/Shell'
import { CardHeader, Kpi, Spinner } from '../components/ui'
import { api } from '../lib/api'
import { usd } from '../lib/format'

const SERIES = '#2a78d6'          // categorical slot 1 (single-series charts)
const BASELINE = '#8a94a5'
const axis = { stroke: 'var(--muted)', fontSize: 11, tickLine: false, axisLine: false }

function TipBox({ children }: { children: React.ReactNode }) {
  return <div className="rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg">{children}</div>
}

export default function Dashboard() {
  const q = useQuery({ queryKey: ['stats'], queryFn: api.stats })
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta, staleTime: Infinity })
  if (q.isLoading || !q.data) return <Spinner />
  const s = q.data
  const sim = s.simulation
  const curve = sim ? [{ budget_pct: 0, detection_rate: 0, hit_rate: 0, inspections: 0, detected: 0, revenue_usd: 0 }, ...sim.targeting_curve]
    .map((c) => ({ ...c, model: +(c.detection_rate * 100).toFixed(1), random: c.budget_pct })) : []
  const flagData = Object.entries(s.flags).map(([code, n]) => ({ code, label: meta.data?.flags[code] ?? code, n })).slice(0, 10)
  const mc = meta.data?.model_card

  return (
    <div className="pb-12">
      <PageHeader title="Supervisor dashboard" subtitle="How the queue is distributed, what the system is flagging, and what inspections are finding." />
      <div className="grid grid-cols-2 gap-3 px-4 md:px-8 lg:grid-cols-4">
        <Kpi label="Shipments" value={s.total} sub="in the current queue" icon={<Boxes size={18} />} />
        <Kpi label="High-risk band" value={s.bands.high ?? 0} sub={`${(((s.bands.high ?? 0) / s.total) * 100).toFixed(0)}% of arrivals`} icon={<AlertOctagon size={18} />} tone="crit" />
        <Kpi label="Inspection hit rate" value={s.hit_rate === null ? '–' : `${Math.round(s.hit_rate * 100)}%`} sub={`${s.findings} findings from ${s.inspected} inspections`} icon={<Crosshair size={18} />} />
        <Kpi label="Revenue recovered" value={sim ? usd(sim.revenue_recovered_by_findings_usd) : '–'} sub={sim ? `of ${usd(sim.revenue_at_risk_total_usd)} at risk in the queue (simulated)` : 'simulation off'} icon={<Coins size={18} />} tone="good" />
      </div>

      <div className="mt-5 grid gap-5 px-4 md:px-8 xl:grid-cols-2">
        {sim && (
          <section className="card xl:col-span-2">
            <CardHeader icon={<FlaskConical size={16} />} title="Targeting power: if officers inspect the top of the ranked queue"
              subtitle={`Share of the ${sim.irregular_total} irregular shipments caught for a given inspection budget. Simulation using synthetic ground truth.`} />
            <div className="grid gap-4 p-5 lg:grid-cols-[minmax(0,1fr)_260px]">
              <div>
              <div className="mb-2 flex items-center gap-5 text-xs text-ink-2">
                <span className="flex items-center gap-2"><svg width="22" height="8" aria-hidden><line x1="0" y1="4" x2="22" y2="4" stroke={SERIES} strokeWidth="2" /><circle cx="11" cy="4" r="3" fill={SERIES} /></svg>CargoLens ranking</span>
                <span className="flex items-center gap-2"><svg width="22" height="8" aria-hidden><line x1="0" y1="4" x2="22" y2="4" stroke={BASELINE} strokeWidth="2" strokeDasharray="5 4" /></svg>Random selection</span>
              </div>
              <div className="h-72">
                <ResponsiveContainer>
                  <LineChart data={curve} margin={{ top: 10, right: 90, bottom: 18, left: 0 }}>
                    <CartesianGrid stroke="var(--line)" strokeDasharray="0" vertical={false} />
                    <XAxis dataKey="budget_pct" type="number" domain={[0, 50]} ticks={[0, 5, 10, 20, 30, 50]} unit="%" {...axis}
                      label={{ value: 'Containers inspected (share of queue)', position: 'insideBottom', offset: -10, fill: 'var(--muted)', fontSize: 11 }} />
                    <YAxis domain={[0, 100]} unit="%" {...axis} width={44} />
                    <Tooltip content={({ active, payload }) => active && payload?.length ? (
                      <TipBox>
                        <div className="font-semibold text-ink">Inspect top {payload[0].payload.budget_pct}% ({payload[0].payload.inspections} containers)</div>
                        <div className="mt-1 text-ink-2">CargoLens ranking: <b>{payload[0].payload.model}%</b> of irregulars caught</div>
                        <div className="text-ink-2">Random selection: <b>{payload[0].payload.random}%</b></div>
                        {payload[0].payload.inspections > 0 && <div className="text-ink-2">Hit rate: <b>{Math.round(payload[0].payload.hit_rate * 100)}%</b> · revenue {usd(payload[0].payload.revenue_usd)}</div>}
                      </TipBox>) : null} />
                    <Line dataKey="random" stroke={BASELINE} strokeWidth={2} strokeDasharray="5 4" dot={false} isAnimationActive={false}>
                      <LabelList dataKey="random" content={({ x, y, index }) => index === curve.length - 1 ? <text x={Number(x) + 8} y={Number(y) + 4} fontSize={11} fill="var(--ink-2)">Random</text> : null} />
                    </Line>
                    <Line dataKey="model" stroke={SERIES} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: 'var(--surface)', fill: SERIES }} activeDot={{ r: 6 }}>
                      <LabelList dataKey="model" content={({ x, y, index }) => index === curve.length - 1 ? <text x={Number(x) + 8} y={Number(y) + 4} fontSize={11} fontWeight={600} fill="var(--ink)">CargoLens</text> : null} />
                    </Line>
                  </LineChart>
                </ResponsiveContainer>
              </div>
              </div>
              <div className="space-y-3 text-sm">
                {sim.targeting_curve.filter((c) => [5, 10, 20].includes(c.budget_pct)).map((c) => (
                  <div key={c.budget_pct} className="rounded-xl bg-surface-2 p-3.5">
                    <div className="text-xs text-muted">Inspect top {c.budget_pct}% ({c.inspections} containers)</div>
                    <div className="mt-0.5 text-lg font-bold num text-ink">{Math.round(c.detection_rate * 100)}% caught</div>
                    <div className="text-xs text-ink-2">{Math.round(c.hit_rate * 100)}% of inspections find something · {usd(c.revenue_usd)} revenue</div>
                  </div>
                ))}
                {mc && (
                  <p className="text-xs leading-relaxed text-muted">
                    Held-out test: catching 90% at a realistic 2% irregularity rate needs ~{(mc.budget_for_90pct_at_2pct * 100).toFixed(1)}% of containers inspected,
                    vs ~{(mc.context_only_budget_for_90pct_at_2pct * 100).toFixed(0)}% using trader/route data alone. Upper-bound figures on synthetic data.
                  </p>
                )}
              </div>
            </div>
          </section>
        )}

        <section className="card">
          <CardHeader title="Risk score distribution" subtitle="Number of shipments per score range" />
          <div className="h-64 p-4">
            <ResponsiveContainer>
              <BarChart data={s.risk_histogram} margin={{ top: 16, right: 8, bottom: 4, left: -16 }}>
                <CartesianGrid stroke="var(--line)" vertical={false} />
                <XAxis dataKey="bucket" {...axis} interval={0} fontSize={10} />
                <YAxis {...axis} allowDecimals={false} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => active && payload?.length ? <TipBox><b className="text-ink">{payload[0].payload.count}</b> <span className="text-ink-2">shipments scored {payload[0].payload.bucket}</span></TipBox> : null} />
                <Bar dataKey="count" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={36}>
                  <LabelList dataKey="count" position="top" fontSize={10} fill="var(--muted)" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="card">
          <CardHeader title="What the system is flagging" subtitle="Shipments carrying each finding (notes excluded)" />
          <div className="h-64 p-4">
            <ResponsiveContainer>
              <BarChart data={flagData} layout="vertical" margin={{ top: 0, right: 36, bottom: 0, left: 8 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="label" {...axis} width={210} fontSize={11} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => active && payload?.length ? <TipBox><b className="text-ink">{payload[0].payload.n}</b> <span className="text-ink-2">shipments: {payload[0].payload.label}</span></TipBox> : null} />
                <Bar dataKey="n" fill={SERIES} radius={[0, 4, 4, 0]} maxBarSize={16}>
                  <LabelList dataKey="n" position="right" fontSize={11} fill="var(--ink-2)" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>
    </div>
  )
}
