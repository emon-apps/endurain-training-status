import '@fontsource-variable/inter'
import './styles/app.css'

import { initTheme } from '@/composables/useTheme'

import { getServerUrl, loadSettings } from './offline/session'

// theme first, so the first paint has the right colours
initTheme()

async function start(): Promise<void> {
  await loadSettings()
  const server = getServerUrl()
  if (!server) {
    const { mountSetup } = await import('./setup/mountSetup')
    await mountSetup()
    return
  }
  // upstream reads the backend host from window.env when its modules load,
  // so the app proper is imported only once the address is known
  window.env = { ENDURAIN_HOST: server }
  const { bootstrap } = await import('./boot')
  await bootstrap()
}

void start().catch((error: unknown) => {
  console.error(error)
  const message = document.createElement('p')
  message.className = 'p-8 font-sans'
  message.textContent = 'Something went wrong while starting the app. Please close and reopen it.'
  document.body.replaceChildren(message)
})
