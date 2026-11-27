import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, type ReactNode } from 'react'
import { api, ApiError, type User } from './api'

interface AuthState { user: User | null; loading: boolean; refresh: () => void; signOut: () => Promise<void> }
const Ctx = createContext<AuthState>({ user: null, loading: true, refresh: () => {}, signOut: async () => {} })

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try { return await api.me() } catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e }
    },
    staleTime: 60_000,
  })
  const value: AuthState = {
    user: me.data ?? null,
    loading: me.isLoading,
    refresh: () => qc.invalidateQueries({ queryKey: ['me'] }),
    signOut: async () => { await api.logout(); qc.clear(); qc.setQueryData(['me'], null) },
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
