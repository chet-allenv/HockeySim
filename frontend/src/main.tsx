import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './styles/app.css'
import './styles/roster.css'
import './styles/activity.css'
import './styles/seasons.css'
import './styles/management.css'
import './styles/season-center.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>)
