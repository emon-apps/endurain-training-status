import { getServerUrl, setServerUrl } from '~/offline/session'

export type ServerCheck =
  | { ok: true; url: string }
  | { ok: false; reason: 'invalid' | 'unreachable' | 'notEndurain' }

/** Accepts what people type: missing scheme, trailing slash, pasted API path. */
export function candidateUrls(input: string): string[] {
  const raw = input.trim().replace(/\/+$/, '').replace(/\/api\/v1$/i, '')
  if (!raw || /\s/.test(raw)) return []
  const withScheme = /^https?:\/\//i.test(raw) ? [raw] : [`https://${raw}`, `http://${raw}`]
  return withScheme.filter((value) => {
    try {
      return Boolean(new URL(value).hostname)
    } catch {
      return false
    }
  })
}

async function ask(url: string): Promise<'ok' | 'unreachable' | 'notEndurain'> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 6000)
  try {
    const response = await Promise.race([
      fetch(`${url}/api/v1/public/server_settings`, {
        headers: { Accept: 'application/json', 'X-Client-Type': 'mobile' },
        credentials: 'omit',
        signal: controller.signal,
      }),
      new Promise<never>((_, reject) => setTimeout(() => reject(new Error('timeout')), 6500)),
    ])
    if (!response.ok) return 'notEndurain'
    const settings = (await response.json()) as Record<string, unknown> | null
    return settings && typeof settings === 'object' && 'units' in settings ? 'ok' : 'notEndurain'
  } catch (error) {
    return error instanceof SyntaxError ? 'notEndurain' : 'unreachable'
  } finally {
    clearTimeout(timer)
  }
}

/** Checks that an Endurain server answers at the address. */
export async function checkServer(input: string): Promise<ServerCheck> {
  const candidates = candidateUrls(input)
  if (candidates.length === 0) return { ok: false, reason: 'invalid' }
  let reason: 'unreachable' | 'notEndurain' = 'unreachable'
  for (const url of candidates) {
    const answer = await ask(url)
    if (answer === 'ok') return { ok: true, url }
    if (answer === 'notEndurain') reason = 'notEndurain'
  }
  return { ok: false, reason }
}

/** Restarts the app on its first page (hash routes survive a reload). */
export function restartApp(): void {
  window.location.hash = ''
  window.location.reload()
}

export async function useServer(url: string): Promise<void> {
  await setServerUrl(url)
  restartApp()
}

export function currentServer(): string {
  return getServerUrl() ?? ''
}
