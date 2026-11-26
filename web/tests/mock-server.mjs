// Serves web/dist and a small fake Endurain API on the same port, for the Playwright checks.
// The API can be switched to "refuse" (connection reset) or "hang" (no answer) to play a lost server.
import { createServer } from 'node:http'
import { existsSync, readFileSync, statSync } from 'node:fs'
import { extname, join, resolve } from 'node:path'

const DIST = resolve(process.env.DIST ?? 'dist')
const PORT = Number(process.env.PORT ?? 4180)
const FIXTURE = process.env.TRAINING_STATUS_FIXTURE ?? ''

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
}

let mode = 'ok'
let refreshToken = 'rt-1'
let tokenCount = 1
const log = []

const today = new Date()
const iso = (daysAgo, hour) => {
  const d = new Date(today)
  d.setDate(d.getDate() - daysAgo)
  d.setHours(hour, 15, 0, 0)
  return d.toISOString().slice(0, 19)
}

function activity(id, name, daysAgo, km, type = 1) {
  const seconds = Math.round(km * 330)
  return {
    id,
    user_id: 1,
    name,
    description: null,
    private_notes: null,
    activity_type: type,
    visibility: 0,
    is_hidden: false,
    gear_id: null,
    start_time: iso(daysAgo, 7),
    start_time_tz_applied: iso(daysAgo, 8),
    end_time: iso(daysAgo, 9),
    timezone: 'Europe/Paris',
    created_at: iso(daysAgo, 9),
    city: 'Grenoble',
    town: null,
    country: 'France',
    distance: Math.round(km * 1000),
    pace: 0.33,
    average_speed: 3.03,
    max_speed: 4.4,
    average_hr: 142,
    max_hr: 171,
    average_power: null,
    max_power: null,
    normalized_power: null,
    average_cad: 86,
    max_cad: 94,
    elevation_gain: 120,
    elevation_loss: 118,
    total_elapsed_time: seconds + 40,
    total_timer_time: seconds,
    calories: Math.round(km * 62),
    hide_start_time: false,
    hide_location: false,
    hide_map: false,
    hide_hr: false,
    hide_power: false,
    hide_cadence: false,
    hide_elevation: false,
    hide_speed: false,
    hide_pace: false,
    hide_laps: false,
    hide_workout_sets_steps: false,
    hide_gear: false,
    is_private: false,
  }
}

const activities = [
  activity(103, 'Sortie du matin', 0, 10.4),
  activity(102, 'Fractionné 6 × 1000 m', 2, 12.1),
  activity(101, 'Sortie longue', 4, 24.3),
]

function streams(id) {
  const points = 240
  const start = Date.now() - 3600_000
  const at = (i) => new Date(start + i * 15_000).toISOString().slice(0, 19)
  const wave = (i, base, amp) => Math.round(base + amp * Math.sin(i / 14) + (i % 5))
  const stream = (n, type, make) => ({
    id: id * 10 + n,
    activity_id: id,
    stream_type: type,
    stream_waypoints: Array.from({ length: points }, (_, i) => ({ time: at(i), ...make(i) })),
    zone_percentages: null,
    strava_activity_stream_id: null,
  })
  return [
    stream(1, 1, (i) => ({ hr: wave(i, 140, 14) })),
    stream(2, 4, (i) => ({ ele: wave(i, 260, 30) })),
    stream(3, 5, (i) => ({ vel: 3 + 0.4 * Math.sin(i / 9) })),
    stream(4, 6, (i) => ({ pace: 0.33 + 0.03 * Math.sin(i / 9) })),
    stream(5, 7, (i) => ({
      lat: 45.188 + 0.012 * Math.sin(i / 38),
      lon: 5.724 + 0.018 * Math.cos(i / 38),
    })),
  ]
}

const profile = {
  id: 1,
  name: 'Test Runner',
  username: 'test',
  email: 'test@example.org',
  preferred_language: 'fr',
  access_type: 'regular',
  active: true,
  mfa_enabled: false,
  photo_path: null,
  is_strava_linked: 0,
  is_garminconnect_linked: 0,
  has_local_password: true,
  units: 'metric',
  currency: 'euro',
  first_day_of_week: 'monday',
  city: null,
  birthdate: null,
  gender: 'male',
  height: 178,
  max_heart_rate: 190,
}

const serverSettings = {
  id: 1,
  login_photo_set: false,
  signup_enabled: false,
  sso_enabled: false,
  local_login_enabled: true,
  sso_auto_redirect: false,
  units: 'metric',
  currency: 'euro',
  public_shareable_links: false,
  public_shareable_links_user_info: false,
  password_type: 'strict',
  password_length_regular_users: 8,
  password_length_admin_users: 12,
  num_records_per_page: 25,
  tileserver_url: 'http://127.0.0.1:9/{z}/{x}/{y}.png',
  tileserver_attribution: 'test tiles',
}

function trainingStatus() {
  if (FIXTURE && existsSync(FIXTURE)) return JSON.parse(readFileSync(FIXTURE, 'utf8'))
  return {
    generated_at: new Date().toISOString(),
    activities_total: 3,
    activities_pending: 0,
    analysing: false,
    engine_version: 1,
    status: 'insufficient',
  }
}

function api(method, path, body, headers) {
  const authed = /^Bearer at-/.test(headers.authorization ?? '')
  const route = `${method} ${path.split('?')[0]}`
  const json = (value, status = 200) => ({ status, value })
  let m

  if (route === 'GET /public/server_settings') return json(serverSettings)
  if (route === 'POST /auth/login') {
    if (headers['x-client-type'] !== 'mobile') return json({ detail: 'expected mobile client' }, 400)
    const form = new URLSearchParams(body)
    if (form.get('password') !== 'secret') return json({ detail: 'Invalid credentials' }, 401)
    tokenCount += 1
    refreshToken = `rt-${tokenCount}`
    return json({
      session_id: 'session-1',
      access_token: `at-${tokenCount}`,
      refresh_token: refreshToken,
      token_type: 'bearer',
      expires_in: 900,
      refresh_token_expires_in: 604800,
    })
  }
  if (route === 'POST /auth/refresh') {
    if (headers.authorization !== `Bearer ${refreshToken}`) return json({ detail: 'bad refresh token' }, 401)
    tokenCount += 1
    refreshToken = `rt-${tokenCount}`
    return json({
      session_id: 'session-1',
      access_token: `at-${tokenCount}`,
      refresh_token: refreshToken,
      token_type: 'bearer',
      expires_in: 900,
      refresh_token_expires_in: 604800,
    })
  }
  if (route === 'POST /auth/logout') return json({ message: 'Logout successful' })
  if (path.startsWith('/public/')) return json(null)
  if (!authed) return json({ detail: 'Access token missing' }, 401)

  if (route === 'GET /profile') return json(profile)
  if ((m = route.match(/^GET \/activities\/user\/1\/page_number\/(\d+)\/num_records\/\d+$/))) {
    return json(m[1] === '1' ? activities : [])
  }
  if (route === 'GET /activities/user/1/page_number/1/num_records/25/list' || /^GET \/activities\/user\/1\/list/.test(route)) {
    return json(activities)
  }
  if ((m = route.match(/^GET \/activities\/(\d+)$/))) {
    const found = activities.find((a) => a.id === Number(m[1]))
    return found ? json(found) : json({ detail: 'not found' }, 404)
  }
  if (route === 'PUT /activities/edit') {
    const patch = JSON.parse(body)
    const found = activities.find((a) => a.id === patch.id)
    if (!found) return json({ detail: 'not found' }, 404)
    Object.assign(found, patch)
    return json(found)
  }
  if ((m = route.match(/^GET \/activities_streams\/activity_id\/(\d+)\/all$/))) return json(streams(Number(m[1])))
  if (/^GET \/activities_(laps|workout_steps|sets)\//.test(route)) return json([])
  if (/^GET \/activities\/user\/1\/(week|month)\/stats$/.test(route)) return json({})
  if (route === 'GET /activities/user/1/thismonth/number') return json(3)
  if (route === 'GET /activities/types') return json({ 1: 'Run' })
  if (route === 'GET /training_status') return json(trainingStatus())
  if (route === 'PUT /training_status/fatigue') return json({ ok: true })
  if (route === 'GET /users/id/1') return json(profile)
  if (/^GET \/health\/(weight|sleep|steps|rhr|water|poop|fasting)$/.test(route)) return json({ total: 0, records: [] })
  if (route === 'GET /health/targets') return json({ id: 1, user_id: 1, weight: null, steps: null, sleep: null })
  if (route === 'GET /gears') return json({ total: 0, records: [] })
  if (route === 'POST /ws/ticket') return json({ detail: 'no realtime in the mock' }, 404)
  if (method === 'GET') return json(null)
  return json({})
}

const server = createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`)

  if (url.pathname === '/__mock/mode') {
    mode = url.searchParams.get('m') ?? 'ok'
    res.end(mode)
    return
  }
  if (url.pathname === '/__mock/log') {
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify(log))
    return
  }

  if (url.pathname.startsWith('/api/v1')) {
    if (mode === 'refuse') return void req.socket.destroy()
    if (mode === 'hang') return
    const chunks = []
    req.on('data', (chunk) => chunks.push(chunk))
    req.on('end', () => {
      const body = Buffer.concat(chunks).toString('utf8')
      const path = url.pathname.slice('/api/v1'.length) + url.search
      log.push({ method: req.method, path, body: req.method === 'GET' ? '' : body, at: Date.now() })
      const { status, value } = api(req.method, path, body, req.headers)
      res.writeHead(status, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify(value))
    })
    return
  }

  let file = join(DIST, decodeURIComponent(url.pathname))
  if (!file.startsWith(DIST)) return void res.writeHead(403).end()
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
  if (!existsSync(file)) return void res.writeHead(404).end('not found')
  res.writeHead(200, { 'Content-Type': MIME[extname(file)] ?? 'application/octet-stream' })
  res.end(readFileSync(file))
})

server.listen(PORT, () => console.log(`mock server on http://localhost:${PORT} (dist: ${DIST})`))
