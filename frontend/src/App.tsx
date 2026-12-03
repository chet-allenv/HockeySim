import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { LeagueProvider } from './hooks/useLeague'
import { AppLayout } from './layouts/AppLayout'
import { Dashboard } from './pages/Dashboard'
import { Franchises, GeneralManagers, Players } from './pages/Directories'
import { FranchiseDetails, PlayerDetails } from './pages/Details'
import { LeagueHistory, Settings } from './pages/Settings'
import { Empty } from './components/ui'
import { Rules } from './pages/Rules'
import { Season } from './pages/Season'
import { Offseason } from './pages/Offseason'
import { Trades } from './pages/Trades'
import { Game } from './pages/Game'
import { AIStudio } from './pages/AIStudio'
import { Newsroom } from './pages/Newsroom'
import { GMDetails } from './pages/GMDetails'

const client = new QueryClient({defaultOptions: {queries: {retry: 1, staleTime: 15000}}})
export function App() {
  return <QueryClientProvider client={client}><BrowserRouter><LeagueProvider><Routes><Route element={<AppLayout/>}>
    <Route index element={<Newsroom/>}/><Route path="overview" element={<Dashboard/>}/><Route path="franchises" element={<Franchises/>}/><Route path="franchises/:id" element={<FranchiseDetails/>}/>
    <Route path="players" element={<Players/>}/><Route path="players/:id" element={<PlayerDetails/>}/><Route path="general-managers" element={<GeneralManagers/>}/>
    <Route path="history" element={<LeagueHistory/>}/><Route path="settings" element={<Settings/>}/><Route path="*" element={<Empty title="Page not found.">Use the league navigation to return to your workspace.</Empty>}/>
    <Route path="rules" element={<Rules/>}/><Route path="season" element={<Season/>}/>
    <Route path="offseason" element={<Offseason/>}/><Route path="trades" element={<Trades/>}/><Route path="games/:id" element={<Game/>}/><Route path="ai" element={<AIStudio/>}/>
    <Route path="newsroom" element={<Newsroom/>}/>
    <Route path="general-managers/:id" element={<GMDetails/>}/>
  </Route></Routes></LeagueProvider></BrowserRouter></QueryClientProvider>
}
