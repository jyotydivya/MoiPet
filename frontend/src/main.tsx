import { StrictMode, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { PetView } from './views/PetView'
import { ChatView } from './chat/ChatView'
import { SettingsView, type Tab, TABS } from './settings/SettingsView'
import { CleaningOverlay } from './effects/CleaningOverlay'
import { useApp } from './stores/app'
import './styles.css'

const params = new URLSearchParams(location.search)
const view = params.get('view') ?? 'pet'
const tabParam = params.get('tab') as Tab | null

function Root() {
  const init = useApp(s => s.init)
  const ready = useApp(s => s.ready)
  useEffect(() => { document.body.className = view === 'pet' || view === 'overlay' ? 'transparent' : 'window'; init() }, [init])
  if (view === 'overlay') return <CleaningOverlay />
  if (!ready) return null
  if (view === 'chat') return <ChatView />
  if (view === 'settings') return <SettingsView initialTab={tabParam && TABS.includes(tabParam) ? tabParam : undefined} />
  return <PetView />
}

createRoot(document.getElementById('root')!).render(<StrictMode><Root /></StrictMode>)
