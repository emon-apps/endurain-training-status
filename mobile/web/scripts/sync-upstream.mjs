// Mirrors the upstream Endurain frontend sources into web/upstream (not committed).
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const source = resolve(process.env.ENDURAIN_FRONTEND ?? fileURLToPath(new URL('../../../frontend', import.meta.url)))
const target = join(web, 'upstream')

if (!existsSync(join(source, 'src', 'main.ts'))) {
  if (existsSync(join(target, 'src', 'main.ts'))) {
    console.warn(`[sync-upstream] ${source} not found, keeping the existing mirror`)
    process.exit(0)
  }
  console.error(`[sync-upstream] no Endurain frontend at ${source} (set ENDURAIN_FRONTEND)`)
  process.exit(1)
}

rmSync(target, { recursive: true, force: true })
cpSync(join(source, 'src'), join(target, 'src'), {
  recursive: true,
  filter: (path) => !path.includes('__tests__'),
})
cpSync(join(source, 'public'), join(target, 'public'), {
  recursive: true,
  // env.js carries a web deployment's host; the app asks the user instead
  filter: (path) => !/(env\.js|site\.webmanifest)$/.test(path),
})
cpSync(join(source, 'env.d.ts'), join(target, 'env.d.ts'))
// upstream reads its own version from ../../package.json
cpSync(join(source, 'package.json'), join(target, 'package.json'))

const upstreamPkg = JSON.parse(readFileSync(join(source, 'package.json'), 'utf8'))
const ownPkg = JSON.parse(readFileSync(join(web, 'package.json'), 'utf8'))

// commit of the checkout, when the .git folder is visible from here
function readCommit() {
  try {
    const gitDir = join(source, '..', '.git')
    const head = readFileSync(join(gitDir, 'HEAD'), 'utf8').trim()
    if (!head.startsWith('ref: ')) return head
    return readFileSync(join(gitDir, head.slice(5)), 'utf8').trim()
  } catch {
    return null
  }
}

writeFileSync(
  join(target, 'UPSTREAM.json'),
  JSON.stringify(
    { source, version: upstreamPkg.version, commit: readCommit(), syncedAt: new Date().toISOString() },
    null,
    2,
  ) + '\n',
)

// early warning when upstream changes its dependencies
const drift = []
for (const [name, range] of Object.entries(upstreamPkg.dependencies ?? {})) {
  const own = ownPkg.dependencies?.[name] ?? ownPkg.devDependencies?.[name]
  if (!own) drift.push(`  missing  ${name}@${range}`)
  else if (own !== range) drift.push(`  differs  ${name}: upstream ${range}, here ${own}`)
}
console.log(`[sync-upstream] mirrored ${source} (v${upstreamPkg.version})`)
if (drift.length) {
  console.warn('[sync-upstream] dependency drift against web/package.json:\n' + drift.join('\n'))
}
