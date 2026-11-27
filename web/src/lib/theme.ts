import { useEffect, useState } from 'react'

export type Theme = 'system' | 'light' | 'dark'

function read(): Theme {
  try { return (localStorage.getItem('cargolens-theme') as Theme) || 'system' } catch { return 'system' }
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(read)
  useEffect(() => {
    const el = document.documentElement
    if (theme === 'system') el.removeAttribute('data-theme')
    else el.setAttribute('data-theme', theme)
    try { localStorage.setItem('cargolens-theme', theme) } catch { /* storage unavailable */ }
  }, [theme])
  return [theme, setTheme]
}
