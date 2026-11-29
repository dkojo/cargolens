// Typed client for the CargoLens API. Cookies carry the session (httpOnly), so no token handling here.

export type Band = 'high' | 'medium' | 'low'
export type Severity = 'high' | 'medium' | 'low' | 'info'
export type Status = 'pending' | 'cleared' | 'inspect' | 'finding' | 'inspected_clear'

export interface User { username: string; name: string; role: 'officer' | 'supervisor' | 'auditor' }

export interface FlagLite { code: string; severity: Severity; title: string; source: string }
export interface Flag extends FlagLite {
  explanation: string
  evidence: Record<string, unknown>
  regions: number[][]
}

export interface QueueItem {
  id: string; arrival_date: string; container_id: string; origin: string; regime: string
  declared: string; risk_score: number; band: Band; status: Status; flags: FlagLite[]; n_flags: number
  weight_diff_pct: number; declared_kg: number; shipper: string; consignee: string; declared_value_usd: number
}

export interface Factor { feature: string; label: string; value: string; group: string; contribution: number; direction: string }

export interface Section { category: string; label: string; x0: number; x1: number; length_m: number; confidence: number; mass_kg: number }

export interface HistoryEntry { id: number; at: string; user: string; role: string; action: string; note: string; payload: Record<string, any>; hash: string }

export interface Outcome {
  simulated: boolean; finding: boolean; irregularity_type: string; explanation: string
  revenue_at_risk_usd: number; prohibited_goods: boolean; concealment_bbox: number[] | null
}

export interface Trader {
  trader_id: string; name: string; country: string; kind: string; years_trading: number; aeo_certified: boolean
  prior_shipments: number; prior_inspections: number; prior_findings: number; specialties: string[]
  personal_declarations_12m: number
}

export interface DeclItem {
  line: number; hs_code: string; description: string; packages: number; package_type: string
  gross_weight_kg: number; customs_value_usd: number
}

export interface ShipmentDetail extends QueueItem {
  rank: number; of: number; simulation: boolean; risk_model: string; history: HistoryEntry[]
  record: {
    declaration: {
      declaration_id: string; container_id: string; arrival_date: string; origin_country: string; port_of_loading: string
      transshipment_ports: string[]; port_of_discharge: string; regime: string; items: DeclItem[]
      total_packages: number; total_gross_weight_kg: number; total_customs_value_usd: number; total_declared_duty_usd: number
    }
    shipper: Trader; consignee: Trader
  }
  analysis: {
    flags: Flag[]
    declaration: { items: (DeclItem & { category: string | null; category_label?: string; duty_pct?: number; value_per_kg?: number; typical_value_per_kg?: number[] })[]; declared_category_share: Record<string, number> }
    weight: { scan_estimate_kg: number; ratio: number; z: number; lower_bound: boolean; evidence: Record<string, number> }
    scan: {
      composition_by_mass: Record<string, number>; composition_by_area: Record<string, number>; sections: Section[]
      goods_confidence: number; concealment: { regions: { bbox: number[]; max_prob: number; area_m2: number; mass_kg: number }[]; max_prob: number }
    }
  }
  risk: { probability: number; risk_score: number; band: Band; top_factors: Factor[]; all_factors: Factor[]; base_log_odds: number }
}

export interface Meta {
  categories: Record<string, { label: string; color: string }>
  flags: Record<string, string>
  scan: { width: number; height: number; layer_scale: number; interior: number[]; px_per_m: number }
  model_card: null | {
    test_n: number; auc: number; average_precision: number; right_flag_fires: Record<string, number>
    false_alarms: Record<string, number>; budget_for_90pct_at_2pct: number; context_only_budget_for_90pct_at_2pct: number
  }
  risk_model: string
  simulation: boolean
  user: User
}

export interface Stats {
  total: number; bands: Record<string, number>; statuses: Record<string, number>; flags: Record<string, number>
  risk_histogram: { bucket: string; count: number }[]; inspected: number; findings: number; hit_rate: number | null
  by_origin: { origin: string; count: number; high: number }[]
  simulation?: {
    irregular_total: number; revenue_at_risk_total_usd: number; revenue_recovered_by_findings_usd: number
    targeting_curve: { budget_pct: number; inspections: number; detected: number; detection_rate: number; hit_rate: number; revenue_usd: number }[]
  }
}

export interface AuditDetail {
  risk_model?: string; risk_score?: number; band?: Band
  // gate verdicts only
  sha256?: string; simulated?: boolean; n?: number; checks?: Record<string, boolean>
  auc?: number; baseline_auc?: number; detection_at_20pct?: number; baseline_detection_at_20pct?: number
  top25_overlap?: number; high_share?: number
}
export interface AuditRow {
  id: number; at: string; user: string; role: string; shipment_id: string; action: string; note: string
  detail: AuditDetail; hash: string; prev_hash: string
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: 'same-origin',
    // The custom header is the CSRF defence: browsers cannot add it to cross-site requests.
    headers: { 'Content-Type': 'application/json', 'X-CargoLens-CSRF': '1' },
    ...init,
  })
  if (!res.ok) {
    let msg = res.statusText
    try { msg = (await res.json()).detail ?? msg } catch { /* not JSON */ }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  me: () => request<User>('/auth/me'),
  login: (username: string, password: string) =>
    request<User>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  logout: () => request<{ ok: boolean }>('/auth/logout', { method: 'POST' }),
  meta: () => request<Meta>('/meta'),
  queue: (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][])
    return request<{ total: number; risk_model: string; items: QueueItem[] }>(`/queue?${qs}`)
  },
  shipment: (id: string) => request<ShipmentDetail>(`/shipments/${encodeURIComponent(id)}`),
  // riskModel: the model whose score this page showed, so the audit entry records what the officer saw
  decide: (id: string, action: 'clear' | 'inspect', note: string, riskModel: string) =>
    request<{ status: Status; outcome: Outcome | null; history: HistoryEntry[] }>(
      `/shipments/${encodeURIComponent(id)}/decision`, { method: 'POST', body: JSON.stringify({ action, note, risk_model: riskModel }) }),
  stats: () => request<Stats>('/stats'),
  audit: (modelsOnly: boolean) => request<AuditRow[]>(`/audit${modelsOnly ? '?models=true' : ''}`),
  verify: () => request<{ valid: boolean; entries_checked: number; broken_at_id?: number; head?: string }>('/audit/verify'),
  layer: (id: string, layer: 'scan' | 'goods' | 'heat') => `/api/shipments/${encodeURIComponent(id)}/layers/${layer}`,
}
