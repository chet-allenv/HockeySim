import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { League } from '../types'

interface LeagueContextValue { league?: League; leagues: League[]; choose: (id: number) => void; isPending: boolean; error: Error | null }
const Context = createContext<LeagueContextValue | null>(null)
export function LeagueProvider({children}: {children: ReactNode}) {
  const query = useQuery({queryKey: ['leagues'], queryFn: api.leagues})
  const [selected, choose] = useState<number>()
  const leagues = query.data ?? []
  const league = leagues.find(l => l.id === selected) ?? leagues[0]
  useEffect(() => { if (league && !selected) choose(league.id) }, [league, selected])
  return <Context.Provider value={{league, leagues, choose, isPending: query.isPending, error: query.error}}>{children}</Context.Provider>
}
export function useLeague() {
  const context = useContext(Context)
  if (!context) throw new Error('LeagueProvider required')
  return context
}
