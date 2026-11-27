import { Lock, ScanSearch, Scale, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Logo } from '../components/Shell'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'

export default function Login() {
  const { refresh } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    try { await api.login(username, password); refresh() }
    catch (err) { setError(err instanceof Error ? err.message : 'Sign-in failed') }
    finally { setBusy(false) }
  }

  return (
    <div className="grid min-h-full lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-[#0b1530] p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <svg className="absolute inset-0 h-full w-full opacity-[0.07]" aria-hidden>
          <defs><pattern id="g" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0v32" fill="none" stroke="#fff" /></pattern></defs>
          <rect width="100%" height="100%" fill="url(#g)" />
        </svg>
        <div className="relative flex items-center gap-3"><Logo size={36} /><span className="text-xl font-bold">CargoLens</span></div>
        <div className="relative max-w-md">
          <h1 className="text-3xl font-bold leading-tight tracking-tight">See what the paperwork doesn't say.</h1>
          <p className="mt-4 text-[15px] leading-relaxed text-blue-100/80">
            CargoLens compares every container's X-ray scan with its declaration, explains each mismatch in plain
            language, and ranks the queue so officers spend their time on the cargo that matters.
          </p>
          <ul className="mt-8 space-y-4 text-sm text-blue-50/90">
            <li className="flex gap-3"><ScanSearch className="shrink-0 text-blue-300" size={20} />Goods map and concealment heatmap on every scan</li>
            <li className="flex gap-3"><Scale className="shrink-0 text-blue-300" size={20} />Physics weight check, independent of any AI</li>
            <li className="flex gap-3"><ShieldCheck className="shrink-0 text-blue-300" size={20} />Every decision sealed in a tamper-evident audit trail</li>
          </ul>
        </div>
        <p className="relative text-xs text-blue-100/50">Proof of concept · fully synthetic data · not an operational system</p>
      </div>
      <div className="grid place-items-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden"><Logo /><span className="text-lg font-bold">CargoLens</span></div>
          <h2 className="text-2xl font-bold tracking-tight text-ink">Sign in</h2>
          <p className="mt-1 text-sm text-muted">Use the demo credentials from <code className="rounded bg-surface-2 px-1 font-mono text-xs">data/app/demo-credentials.txt</code></p>
          <label className="mt-8 block text-sm font-medium text-ink-2" htmlFor="u">Username</label>
          <input id="u" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required
            className="mt-1.5 w-full rounded-lg border border-line bg-surface px-3 py-2.5 text-sm text-ink outline-none transition focus:border-accent focus:ring-4 focus:ring-accent/15" />
          <label className="mt-4 block text-sm font-medium text-ink-2" htmlFor="p">Password</label>
          <input id="p" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required
            className="mt-1.5 w-full rounded-lg border border-line bg-surface px-3 py-2.5 text-sm text-ink outline-none transition focus:border-accent focus:ring-4 focus:ring-accent/15" />
          {error && <p className="mt-3 rounded-lg bg-crit/10 px-3 py-2 text-sm text-crit" role="alert">{error}</p>}
          <button disabled={busy} className="mt-6 flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-accent-ink shadow-sm transition hover:opacity-90 disabled:opacity-60">
            <Lock size={15} />{busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  )
}
