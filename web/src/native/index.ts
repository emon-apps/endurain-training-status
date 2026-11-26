import { Capacitor } from '@capacitor/core'
import { App } from '@capacitor/app'
import { Network } from '@capacitor/network'
import { SplashScreen } from '@capacitor/splash-screen'
import { StatusBar, Style } from '@capacitor/status-bar'
import { watch } from 'vue'
import type { Router } from 'vue-router'

import { useTheme } from '@/composables/useTheme'

const native = Capacitor.isNativePlatform()

// routes where "back" leaves the app instead of walking the history
const ROOT_ROUTES = new Set(['home', 'login'])

function paintStatusBar(theme: 'light' | 'dark'): void {
  // same colour as the top bar (--card) in each theme
  const color = theme === 'dark' ? '#27272a' : '#ffffff'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color)
  if (!native) return
  void StatusBar.setOverlaysWebView({ overlay: false }).catch(() => undefined)
  void StatusBar.setBackgroundColor({ color }).catch(() => undefined)
  void StatusBar.setStyle({ style: theme === 'dark' ? Style.Dark : Style.Light }).catch(
    () => undefined,
  )
}

/** Wires the phone's back button, status bar and network events. No-op in a browser. */
export function initNative(router: Router | null, onNetworkChange?: (online: boolean) => void): void {
  const { theme } = useTheme()
  watch(theme, (value) => paintStatusBar(value), { immediate: true })

  if (!native) return

  void App.addListener('backButton', ({ canGoBack }) => {
    const name = router?.currentRoute.value.name
    const atRoot = !router || (typeof name === 'string' && ROOT_ROUTES.has(name))
    if (atRoot || !canGoBack) {
      void App.exitApp()
    } else {
      window.history.back()
    }
  })

  if (onNetworkChange) {
    void Network.getStatus().then((status) => onNetworkChange(status.connected))
    void Network.addListener('networkStatusChange', (status) => onNetworkChange(status.connected))
    void App.addListener('resume', () => {
      void Network.getStatus().then((status) => onNetworkChange(status.connected))
    })
  }
}

let splashHidden = false

/** Hides the splash screen once something real is on screen. */
export function firstViewReady(): void {
  if (splashHidden) return
  splashHidden = true
  if (native) void SplashScreen.hide().catch(() => undefined)
}

// never leave the splash up if the first view fails to come
if (native) setTimeout(firstViewReady, 4000)
