import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import vueI18n from '@intlify/unplugin-vue-i18n/vite'

const here = (path: string) => fileURLToPath(new URL(path, import.meta.url))
const upstream = (path: string) => here(`./upstream/${path}`)
const appVersion: string = JSON.parse(readFileSync(here('../package.json'), 'utf8')).version

/**
 * Upstream modules replaced by a mobile version. Keep this list short: each
 * entry is a place an upstream update can break (see README).
 */
const OVERRIDES: Record<string, string> = {
  'src/services/http.ts': 'src/overrides/http.ts',
  'src/features/trainingStatus/components/WeekCalendarButton.vue':
    'src/overrides/WeekCalendarButton.vue',
}

/**
 * One-line edits applied to upstream modules at build time. The build fails
 * when a pattern is no longer found, so a silent regression is not possible.
 */
const PATCHES: Array<{ file: string; find: string; replace: string }> = [
  // hash history: the app is served from files, deep paths do not exist
  {
    file: 'src/router/index.ts',
    find: '  createWebHistory,\n',
    replace: '  createWebHashHistory,\n',
  },
  {
    file: 'src/router/index.ts',
    find: 'createWebHistory(import.meta.env.BASE_URL)',
    replace: 'createWebHashHistory()',
  },
  // no call to api.github.com from the phone
  {
    file: 'src/features/core/services/updateCheck.ts',
    find: 'await fetch(LATEST_RELEASE_URL, { signal })',
    replace: 'await Promise.reject<Response>(new Error("disabled"))',
  },
  {
    file: 'src/features/core/services/updateCheck.ts',
    find: 'await fetch(RELEASES_LIST_URL, { signal })',
    replace: 'await Promise.reject<Response>(new Error("disabled"))',
  },
]

function mobileLayer(): Plugin {
  const overrides = new Map(
    Object.entries(OVERRIDES).map(([from, to]) => [upstream(from), here(`./${to}`)]),
  )
  const patches = new Map<string, typeof PATCHES>()
  for (const patch of PATCHES) {
    const id = upstream(patch.file)
    patches.set(id, [...(patches.get(id) ?? []), patch])
  }
  const applied = new Set<string>()

  return {
    name: 'endurain-mobile-layer',
    enforce: 'pre',
    buildStart() {
      for (const [from, to] of overrides) {
        if (!existsSync(from)) this.error(`override target missing upstream: ${from}`)
        if (!existsSync(to)) this.error(`override file missing: ${to}`)
      }
      // check patches up front so a renamed upstream file cannot slip through
      for (const [id, list] of patches) {
        const code = existsSync(id) ? readFileSync(id, 'utf8') : ''
        for (const patch of list) {
          if (!code.includes(patch.find)) {
            this.error(`patch no longer applies to ${patch.file}: "${patch.find}"`)
          }
        }
      }
    },
    async resolveId(source, importer, options) {
      if (!importer || source.startsWith('\0')) return null
      const resolved = await this.resolve(source, importer, { ...options, skipSelf: true })
      if (!resolved) return null
      const target = overrides.get(resolved.id.split('?')[0] ?? '')
      if (target && importer.split('?')[0] !== target) return target
      return null
    },
    transform(code, id) {
      const list = patches.get(id.split('?')[0] ?? '')
      if (!list) return null
      let next = code
      for (const patch of list) {
        next = next.replace(patch.find, patch.replace)
        applied.add(patch.find)
      }
      return { code: next, map: null }
    },
  }
}

export default defineConfig({
  base: './',
  define: { __APP_VERSION__: JSON.stringify(appVersion) },
  publicDir: here('./upstream/public'),
  plugins: [
    mobileLayer(),
    vue(),
    tailwindcss(),
    vueI18n({
      include: [here('./upstream/src/i18n/locales/**'), here('./src/locales/messages/**')],
      strictMessage: true,
      escapeHtml: true,
    }),
  ],
  resolve: {
    alias: {
      '@': here('./upstream/src'),
      '~': here('./src'),
    },
  },
  build: {
    target: 'es2022',
    chunkSizeWarningLimit: 1500,
  },
  server: { host: true, port: 5180 },
  preview: { host: true, port: 4180 },
})
