export const kg = (v: number) => `${Math.round(v).toLocaleString()} kg`
export const usd = (v: number) => `$${Math.round(v).toLocaleString()}`
export const pct = (v: number, d = 0) => `${(v * 100).toFixed(d)}%`
export const signedPct = (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(0)}%`

export const REGIME_LABEL: Record<string, string> = {
  commercial_import: 'Commercial import',
  personal_effects_relief: 'Personal effects',
}

export const STATUS_LABEL: Record<string, string> = {
  pending: 'Awaiting decision',
  cleared: 'Cleared',
  inspect: 'Sent to inspection',
  finding: 'Finding confirmed',
  inspected_clear: 'Inspected, nothing found',
}

export const SOURCE_LABEL: Record<string, string> = {
  physics: 'Physics',
  rules: 'Rules',
  ml: 'AI model',
  'rules+ml': 'Rules + AI',
}

export const IRREGULARITY_LABEL: Record<string, string> = {
  clean: 'No irregularity',
  misdeclared_goods: 'Misdeclared goods',
  underdeclared_weight: 'Under-declared weight',
  concealment: 'Concealment',
  undeclared_items: 'Undeclared goods',
  hs_misclassification: 'HS misclassification',
  commercial_in_personal_effects: 'Commercial goods in personal effects',
}

export function timeAgo(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return new Date(iso).toLocaleDateString()
}
