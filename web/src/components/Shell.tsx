import clsx from 'clsx'
import { BookOpen, ClipboardList, LayoutDashboard, LogOut, Monitor, Moon, ScrollText, Sun } from 'lucide-react'
import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { useTheme, type Theme } from '../lib/theme'

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="8" fill="#1e3a8a" />
      <rect x="5" y="10" width="17" height="11" rx="1.5" fill="none" stroke="#bfdbfe" strokeWidth="2" />
      <path d="M9 10v11M13 10v11M17 10v11" stroke="#bfdbfe" strokeWidth="1.2" />
      <circle cx="22" cy="19" r="5" fill="#1e3a8a" stroke="#fff" strokeWidth="2" />
      <path d="m25.5 22.5 3 3" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  )
}

const NAV = [
  { to: '/', label: 'Risk queue', icon: ClipboardList, roles: ['officer', 'supervisor', 'auditor'] },
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, roles: ['supervisor', 'auditor'] },
  { to: '/audit', label: 'Audit trail', icon: ScrollText, roles: ['supervisor', 'auditor'] },
  { to: '/how-it-works', label: 'How it works', icon: BookOpen, roles: ['officer', 'supervisor', 'auditor'] },
]

function ThemeSwitch() {
  const [theme, setTheme] = useTheme()
  const opts: { v: Theme; icon: typeof Sun; label: string }[] = [
    { v: 'light', icon: Sun, label: 'Light' }, { v: 'system', icon: Monitor, label: 'System' }, { v: 'dark', icon: Moon, label: 'Dark' },
  ]
  return (
    <div className="flex rounded-lg border border-line bg-surface-2 p-0.5" role="radiogroup" aria-label="Theme">
      {opts.map(({ v, icon: Icon, label }) => (
        <button key={v} role="radio" aria-checked={theme === v} aria-label={label} title={label} onClick={() => setTheme(v)}
          className={clsx('grid flex-1 place-items-center rounded-md py-1.5 transition', theme === v ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink')}>
          <Icon size={14} />
        </button>
      ))}
    </div>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { user, signOut } = useAuth()
  const items = NAV.filter((n) => user && n.roles.includes(user.role))
  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-line bg-surface md:flex">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <Logo />
          <div>
            <div className="text-[15px] font-bold tracking-tight text-ink">CargoLens</div>
            <div className="text-[11px] text-muted">Port Meridian · PoC</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === '/'}
              className={({ isActive }) => clsx('flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition',
                isActive ? 'bg-accent-soft text-accent' : 'text-ink-2 hover:bg-surface-2 hover:text-ink')}>
              <Icon size={17} />{label}
            </NavLink>
          ))}
        </nav>
        <div className="space-y-3 border-t border-line p-4">
          <div className="rounded-lg bg-surface-2 px-3 py-2 text-[11px] leading-snug text-muted">
            <span className="font-semibold text-ink-2">Synthetic data.</span> All shipments, traders and places are fictional.
          </div>
          <ThemeSwitch />
          {user && (
            <div className="flex items-center justify-between">
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-ink">{user.name}</div>
                <div className="text-xs capitalize text-muted">{user.role}</div>
              </div>
              <button onClick={signOut} className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Sign out" title="Sign out">
                <LogOut size={16} />
              </button>
            </div>
          )}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="flex items-center justify-between border-b border-line bg-surface px-4 py-3 md:hidden">
          <div className="flex items-center gap-2"><Logo size={24} /><span className="font-bold">CargoLens</span></div>
          <nav className="flex gap-1">
            {items.map(({ to, icon: Icon, label }) => (
              <NavLink key={to} to={to} end={to === '/'} aria-label={label}
                className={({ isActive }) => clsx('rounded-lg p-2', isActive ? 'bg-accent-soft text-accent' : 'text-muted')}>
                <Icon size={18} />
              </NavLink>
            ))}
          </nav>
        </header>
        <main className="min-w-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  )
}

export function PageHeader({ title, subtitle, right }: { title: ReactNode; subtitle?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 px-4 pb-4 pt-6 md:px-8">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-ink md:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {right}
    </div>
  )
}
