// Serves web/dist and a small fake Endurain API on the same port, for the Playwright checks.
// The API can be switched to "refuse" (connection reset) or "hang" (no answer) to play a lost server.
import { createServer, request as httpRequest } from 'node:http'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, statSync } from 'node:fs'
import { extname, join, resolve } from 'node:path'

const DIST = resolve(process.env.DIST ?? 'dist')
const PORT = Number(process.env.PORT ?? 4180)
// The API also listens on a second address. A page on localhost and an API on 127.0.0.1 are
// two different sites, like https://localhost and the user's server in the Android webview.
const API_PORT = Number(process.env.API_PORT ?? 4181)

// 1x1 WebP, standing in for a rendered map thumbnail
const THUMBNAIL = Buffer.from('UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=', 'base64')

// What the real backend sets on every answer (core/security_headers.py). `same-site` makes
// the browser refuse a plain <img> from another site; fetch() with CORS is not concerned.
const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Resource-Policy': 'same-site',
}

// The webview's fetch goes through native HTTP and knows no CORS. A desktop browser does,
// so the mock allows the test page; the real backend would not, and does not need to.
function corsHeaders(req) {
  return {
    'Access-Control-Allow-Origin': req.headers.origin ?? '*',
    'Access-Control-Allow-Headers': req.headers['access-control-request-headers'] ?? '*',
    'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS',
    'Access-Control-Expose-Headers': 'Retry-After, ETag',
    Vary: 'Origin',
  }
}
const FIXTURE = process.env.TRAINING_STATUS_FIXTURE ?? ''
// when set (http://host:port), /api/v1 is forwarded to a real backend instead of the fake one
const BACKEND = process.env.BACKEND ?? ''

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
let pendingChallenge = null
let sessionDays = { vo2max: null, threshold: null, hills: null, runs_per_week: null, version: 0 }
const fixtureStatus = FIXTURE && existsSync(FIXTURE) ? JSON.parse(readFileSync(FIXTURE, 'utf8')) : null
// The versioned records the fake API keeps, by the name /__mock/advance takes. The setting starts as the
// fixture's status reports it; a stored value means a row, so version 1.
const givenEasyHr = fixtureStatus?.balance?.easy_hr_given ?? null
// No race is aimed at until one is written: every field null at version 0, as the server reads a missing row.
const versioned = {
  settings: { easy_hr: givenEasyHr, version: givenEasyHr === null ? 0 : 1 },
  goal: { day: null, kind: null, distance_m: null, ascent_m: null, target_seconds: null, version: 0 },
  'strength-settings': { enabled: true, equipment: [], day_a: null, day_b: null, version: 0 },
  // a missing row reads as normal at version 0
  intent: { intent: 'normal', version: 0 },
  // no quality chosen until one is written; `last_day` is derived on each answer, as the server does
  focus: { quality: null, weeks: null, version: 0 },
  // already saved once and cleared, so that a check opening the card writes at version 1
  'declared-level': { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null, version: 1 },
}

// Every run summary of a status, wherever the status lists it.
const runSummaries = (status) => [
  ...(status.activities ?? []),
  ...(status.races ?? []),
  ...(status.predictions?.ignored ?? []),
  ...(status.predictions?.reference ? [status.predictions.reference] : []),
]
const fixtureRuns = new Map(fixtureStatus ? runSummaries(fixtureStatus).map((s) => [s.activity_id, s]) : [])

// A day's fatigue rating is its own record, `fatigue/<day>`, at version 0 and no rating until written. The flags
// of an analysed run share one record, `activity/<id>`, from the fixture's flags at version 1, as its analysis row
// starts; a run the fixture does not hold has none.
function record(key) {
  const day = key.match(/^fatigue\/(\d{4}-\d{2}-\d{2})$/)?.[1]
  if (day) versioned[key] ??= { date: day, rating: null, version: 0 }
  const run = fixtureRuns.get(key.match(/^activity\/(.+)$/)?.[1])
  if (run) versioned[key] ??= { is_race: run.is_race, ignored: run.ignored, version: 1 }
  return versioned[key]
}
let moves = []
let moveCount = 0
const MOVE_ROLES = ['main', 'upkeep', 'long', 'strength_a', 'strength_b']
// What today is, as /__mock/today-run sets it: the fixture's own day, a Sunday long run with or without blocks, or
// `held`: the fixture's day with its 6 × 2 min done, whose run is the only one the mock has an analysis for.
let todayRun = 'fixture'
// Where /__mock/strength-b puts session B: as the fixture places it, or today, to do or done.
let strengthB = 'fixture'
// The sessions on the watch, by `<date>/<kind>`: /__mock/today-run forgets the runs, /__mock/strength-b the strength.
const watchSends = new Map()
const WORKOUT_KINDS = ['run', 'strength_a', 'strength_b']
let sendCount = 0
// /__mock/workout-job?hold=1 keeps the watch send running until released, so the screen can be read while it runs.
let workoutJobHeld = false
// The weeks after this one, as /__mock/ahead sets it: four of them, or none during a pause.
let ahead = 'weeks'
// /__mock/heavy?on=1 triples the kilometres and quadruples the load of every week: the widest figures a week shows.
let heavy = false
// Where the race served is, as /__mock/race?at= sets it: the stored day, a far or past one that leaves it stored, or none.
let raceAt = 'stored'
// /__mock/level?known=0 serves the status gen_status.py built for the same athlete with no level: its goal and weeks
// ahead are the engine's own, as the server sends them without a level, not the mock's.
let levelKnown = true
const UNKNOWN_FIXTURE = FIXTURE.replace(/\.json$/, '-unknown.json')
// /__mock/no-activity?on=1 serves the status of an account with no activity, as the server builds it: no `load`.
let noActivity = false
const heavier = (figures) => (heavy ? { ...figures, km: figures.km * 3, load: figures.load * 4 } : figures)
const WORKOUT_JOB = '0b7a0c1e-0000-4000-8000-0000000000f1'
const REFRESH_JOB = '0b7a0c1e-0000-4000-8000-0000000000f2'
const log = []

const USER_ID = '0b7a0c1e-0000-4000-8000-000000000001'
const SESSION_ID = '0b7a0c1e-0000-4000-8000-0000000000aa'
const DEVICE_ID = 'D'.repeat(43)
const uuid = (n) => `0b7a0c1e-0000-4000-8000-${String(n).padStart(12, '0')}`
// The run a day opens on, by its date: one for a day run, none for a day of nothing.
const runOf = (done) => (done.km > 0 ? uuid(Number(done.day.replaceAll('-', ''))) : null)

const today = new Date()
const iso = (daysAgo, hour) => {
  const d = new Date(today)
  d.setDate(d.getDate() - daysAgo)
  d.setHours(hour, 15, 0, 0)
  return d.toISOString().slice(0, 19) + 'Z'
}

function activity(n, name, daysAgo, km) {
  const seconds = Math.round(km * 330)
  return {
    id: uuid(n),
    user_id: USER_ID,
    name,
    description: null,
    private_notes: null,
    activity_type: 'run',
    visibility: 'public',
    is_hidden: false,
    gear_id: null,
    version: 1,
    // a signed, token-gated path, as the backend returns it for local storage
    map_thumbnail_url: `/api/v1/activities/${uuid(n)}/thumbnail?t=signed-${n}`,
    start_time: iso(daysAgo, 7),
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
    total_cycles: null,
    strava_activity_id: null,
    garminconnect_activity_id: null,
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
  }
}

const activities = [
  activity(103, 'Sortie du matin', 0, 10.4),
  activity(102, 'Fractionné 6 × 1000 m', 2, 12.1),
  activity(101, 'Sortie longue', 4, 24.3),
]

const page = (items) => ({ items, total: items.length, page: 1, num_records: 25, next: null })

// A triangle between 0 and 1, `period` samples long.
const tooth = (i, period) => (i % period < period / 2 ? (2 * (i % period)) / period : 2 - (2 * (i % period)) / period)

function streams(id) {
  // One sample a second with 20 s teeth on a slow wave: the whole hour draws smoothed, a zoom shows the teeth.
  const dense = id === uuid(102)
  const points = dense ? 3600 : 240
  const start = Date.now() - 3600_000
  const at = (i) => new Date(start + i * (dense ? 1000 : 15_000)).toISOString().slice(0, 19) + 'Z'
  const wave = (i, base, amp) => Math.round(base + amp * Math.sin(i / 14) + (i % 5))
  const stream = (n, type, make) => ({
    id: uuid(900 + n),
    activity_id: id,
    stream_type: type,
    stream_waypoints: Array.from({ length: points }, (_, i) => ({ time: at(i), ...make(i) })),
    zone_percentages: null,
    strava_activity_stream_id: null,
  })
  return [
    stream(1, 'heart_rate', (i) => ({ hr: dense ? 140 + 12 * Math.sin(i / 190) + 8 * tooth(i, 20) : wave(i, 140, 14) })),
    stream(2, 'elevation', (i) => ({ ele: wave(i, 260, 30) })),
    stream(3, 'speed', (i) => ({ vel: dense ? 3 + 0.2 * Math.sin(i / 190) + 0.4 * tooth(i, 20) : 3 + 0.4 * Math.sin(i / 9) })),
    stream(4, 'pace', (i) => ({ pace: dense ? 0.33 + 0.02 * Math.sin(i / 190) + 0.03 * tooth(i, 20) : 0.33 + 0.03 * Math.sin(i / 9) })),
    stream(5, 'map', (i) => ({
      lat: 45.188 + 0.012 * Math.sin(i / 38),
      lon: 5.724 + 0.018 * Math.cos(i / 38),
    })),
  ]
}

const profile = {
  id: USER_ID,
  name: 'Test Runner',
  username: 'test',
  email: 'test@example.org',
  preferred_language: 'fr',
  access_type: 'regular',
  active: true,
  mfa_enabled: false,
  // signed like the previews: /users/{id}/photo?t=...
  photo_path: `/api/v1/users/${USER_ID}/photo?t=signed-photo`,
  is_strava_linked: false,
  is_garminconnect_linked: true,
  has_local_password: true,
  units: 'metric',
  currency: 'euro',
  first_day_of_week: 'monday',
  city: null,
  birthdate: null,
  gender: 'male',
  height: 178,
  max_heart_rate: 190,
  version: 1,
}
// versioned like the other records, so that PATCH /profile and /__mock/advance follow it
versioned.profile = profile

const serverSettings = {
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
  map_background_color: '#dddddd',
  allowed_redirect_uris: [],
}

// A write to a versioned record names the version it read, as the server requires. `validate` stands for the
// request schema: the server checks the header first, then the body, and the version last.
function versionedWrite(key, headers, body, validate = () => null) {
  const stored = record(key)
  if (headers['if-match'] === undefined) return problem(428, 'precondition-required', 'If-Match is required')
  if (headers['if-match'] === '*') return problem(400, 'invalid-input', 'If-Match must name the ETag you read, not the wildcard')
  const refused = validate(JSON.parse(body || '{}'))
  if (refused) return refused
  // after the header, as the server's dependency answers first; before the version, which must not tell
  if (!stored) return problem(404, 'not-found', 'Activity analysis not found')
  if (headers['if-match'] !== `"${stored.version}"`) return problem(412, 'precondition-failed', 'stale')
  const changes = JSON.parse(body)
  // a write that changes nothing keeps the version, as SQLAlchemy emits no UPDATE; and the server keeps no
  // row for a day cleared before it was ever rated
  const unchanged = Object.entries(changes).every(([field, value]) => stored[field] === value)
  if (unchanged && (stored.version > 0 || key.startsWith('fatigue/'))) return { status: 200, value: stored }
  versioned[key] = { ...stored, ...changes, version: stored.version + 1 }
  return { status: 200, value: versioned[key] }
}

// The rules of the server's `Goal` schema; every field null removes the race.
const ROAD_METRES = { '5k': 5000, '10k': 10000, half: 21097.5, marathon: 42195 }
const GOAL_FIELDS = ['day', 'kind', 'distance_m', 'ascent_m', 'target_seconds']
function goalRefused(goal) {
  const invalid = (field, message, type) => ({
    status: 422,
    value: {
      type: 'urn:endurain:error:validation-failed',
      title: 'Unprocessable Content',
      status: 422,
      detail: 'The request could not be validated.',
      errors: [{ field, message, type }],
    },
  })
  const extra = Object.keys(goal).find((field) => !GOAL_FIELDS.includes(field))
  if (extra) return invalid(`body.${extra}`, 'Extra inputs are not permitted', 'extra_forbidden')
  const missing = GOAL_FIELDS.find((field) => !(field in goal))
  if (missing) return invalid(`body.${missing}`, 'Field required', 'missing')
  const { day, kind, distance_m: distance, ascent_m: ascent, target_seconds: target } = goal
  if (GOAL_FIELDS.every((field) => goal[field] == null)) return null
  if (kind != null && kind !== 'trail' && !(kind in ROAD_METRES)) return invalid('body.kind', 'Input should be a race kind', 'literal_error')
  if (target != null) {
    const time = (message) => invalid('body.target_seconds', `Value error, ${message}`, 'value_error')
    if (!Number.isInteger(target) || target <= 0) return time('The target time is whole seconds above 0')
    if (kind == null) return time('A target time needs its race')
    if (kind === 'trail') return time('A trail takes no target time')
    const speed = ROAD_METRES[kind] / target
    if (!(speed >= 1.5 && speed <= 7)) return time('The target time is not one a runner can run')
  }
  const race = (message) => invalid('body', `Value error, ${message}`, 'value_error')
  if (day == null || kind == null || distance == null) return race('A goal needs its day, kind and distance, or every field null to remove it')
  // "today" is the fixture's own day, as `suggestionGoal` counts it: the machine's date would refuse the checks' race
  // once the frozen fixture falls far enough behind
  const now = new Date()
  const today =
    fixtureStatus?.suggestion?.day ??
    `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  if (day < today) return race('The race day is in the past')
  if (kind === 'trail') return ascent == null ? race('A trail needs its climb, 0 when flat') : null
  if (ascent != null) return race('Only a trail has a climb')
  if (distance !== ROAD_METRES[kind]) return race(`A ${kind} is ${ROAD_METRES[kind]} metres`)
  return null
}

// The rules of the server's `DeclaredLevel` schema; every field null clears it.
const LEVEL_FIELDS = ['race_kind', 'race_seconds', 'race_day', 'vma_kmh', 'vma_day']
function levelRefused(level) {
  const refused = (message) => problem(422, 'validation-failed', message)
  const fields = Object.keys(level)
  if (fields.length !== LEVEL_FIELDS.length || !LEVEL_FIELDS.every((field) => field in level)) {
    return refused(`expected exactly the fields ${LEVEL_FIELDS.join(', ')}`)
  }
  const { race_kind: kind, race_seconds: seconds, race_day: raceDay, vma_kmh: vma, vma_day: vmaDay } = level
  const race = [kind, seconds, raceDay]
  if (race.some((v) => v == null) && race.some((v) => v != null)) return refused('A race needs its distance, time and day')
  if ((vma == null) !== (vmaDay == null)) return refused('A VMA needs its speed and day')
  if (kind != null && !(kind in ROAD_METRES)) return refused('Input should be a race kind')
  if (seconds != null && (!Number.isInteger(seconds) || !(ROAD_METRES[kind] / seconds >= 1.5 && ROAD_METRES[kind] / seconds <= 7))) {
    return refused('The race time is not one a runner can run')
  }
  if (vma != null && !(vma >= 8 && vma <= 26)) return refused('A VMA is between 8 and 26 km/h')
  const now = new Date()
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  if ([raceDay, vmaDay].some((day) => day != null && day > today)) return refused('The day is in the future')
  return null
}

const INTENTS = ['maintain', 'normal', 'performance']
function intentRefused(body) {
  const fields = Object.keys(body)
  if (fields.length === 1 && INTENTS.includes(body.intent)) return null
  return problem(422, 'validation-failed', `expected {"intent": one of ${INTENTS.join(', ')}}`)
}

const QUALITIES = ['threshold', 'vo2max', 'hills']
function focusRefused(body) {
  const { quality, weeks } = body
  const fields = Object.keys(body)
  if (fields.length === 2 && 'quality' in body && 'weeks' in body) {
    if (quality === null && weeks === null) return null
    if (QUALITIES.includes(quality) && Number.isInteger(weeks) && weeks >= 1 && weeks <= 12) return null
  }
  return problem(422, 'validation-failed', `expected {"quality": one of ${QUALITIES.join(', ')}, "weeks": 1..12}, or both null`)
}

// The Sunday that ends the `weeks`-th week counted from this one, in the server's local time.
function focusRead(stored) {
  if (stored.quality === null) return { quality: null, weeks: null, last_day: null, version: stored.version }
  const now = new Date()
  const last = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7) + 7 * stored.weeks - 1)
  const day = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, '0')}-${String(last.getDate()).padStart(2, '0')}`
  return { ...stored, last_day: day }
}

// Plausible predicted times of a road race, in seconds, with a range around each.
const PREDICTED_SECONDS = { '5k': 1260, '10k': 2640, half: 5880, marathon: 12300 }
// the server's `RACE_MARKS_KM`
const RACE_MARKS_KM = {
  '5k': [1, 2, 3, 4],
  '10k': [2, 4, 5, 6, 8],
  half: [5, 10, 15, 20],
  marathon: [5, 10, 15, 20, ROAD_METRES.half / 1000, 25, 30, 35, 40],
}

// The weeks of the race, phased back from it: one of taper, up to eight specific, for a marathon up to six of `lead`,
// every fourth before the specific ones light. Not the server's plan: a layout the page can be checked against, which
// keeps a race 45 days ahead in its specific weeks. The preparation's weeks up to this one carry what was run.
function raceWeeks(today, day, kind) {
  const mondayOf = (d) => addDays(d, -((new Date(`${d}T00:00:00Z`).getUTCDay() + 6) % 7))
  const current = mondayOf(today)
  const raceMonday = mondayOf(day)
  const lead = kind === 'marathon' ? 15 : 9
  const preparation = addDays(raceMonday, -7 * lead)
  const first = preparation < current ? preparation : current
  const count = Math.round((Date.parse(raceMonday) - Date.parse(first)) / (7 * 86_400_000)) + 1
  const until = day < today ? day : today
  return Array.from({ length: count }, (_, i) => {
    const start = addDays(first, 7 * i)
    const before = count - 1 - i
    const phase = before === 0 ? 'race' : before === 1 ? 'taper' : before <= 9 ? 'specific' : before <= lead ? 'lead' : 'general'
    // never a week behind, nor any once the race is past
    const light = day >= today && start >= current && before > 9 && before % 4 === 0
    const ran = start >= preparation && start <= current
    return { start_date: start, phase, is_light: light, done: ran ? weekDone(ranDays(current, start, until), current, start, phase) : null }
  })
}

// A week's days run before `until`, as the week route serves them: a row of the race's page agrees with its week.
const ranDays = (current, start, until) =>
  pastWeek(current, start).days.filter((day) => day.date < until && day.done.km > 0)
const tenth = (km) => Math.round(km * 10) / 10

// The week two back did not keep its plan: no main session was proposed in it.
function weekDone(days, current, start, phase) {
  const back = Math.round((Date.parse(current) - Date.parse(start)) / (7 * 86_400_000))
  return {
    run_km: tenth(days.reduce((total, day) => total + day.done.km, 0)),
    longest_run_km: tenth(Math.max(0, ...days.map((day) => day.done.km))),
    is_main_session_run: phase === 'specific' && back !== 2 && days.some((day) => day.done.hard),
  }
}

// The server's `GoalPreparation` from the same days; the mean leaves out this week and the race week.
function preparationOf(weeks, today, day, current) {
  const ran = weeks.filter((week) => week.done)
  if (!ran.length) return null
  const until = day < today ? day : today
  const raceMonday = weeks.at(-1).start_date
  let longest = null
  for (const week of ran) {
    for (const d of ranDays(current, week.start_date, until)) {
      if (longest === null || tenth(d.done.km) > longest.km) longest = { km: tenth(d.done.km), date: d.date }
    }
  }
  const finished = ran.filter((week) => week.start_date < current && week.start_date < raceMonday)
  return {
    start_date: ran[0].start_date,
    longest_run_km: longest?.km ?? null,
    longest_run_date: longest?.date ?? null,
    weekly_run_km: finished.length ? tenth(finished.reduce((total, week) => total + week.done.run_km, 0) / finished.length) : null,
    main_sessions_run: ran.filter((week) => week.done.is_main_session_run).length,
  }
}

// The stored race as the suggestion names it, counted from the status's own day, in the phase of this week. At
// /__mock/race?at=far 350 days ahead, at=past 3 days behind with its weeks kept, at=gone no race.
function suggestionGoal(today) {
  const { kind } = versioned.goal
  if (!versioned.goal.day || !kind || raceAt === 'gone') return null
  const day = raceAt === 'far' ? addDays(today, 350) : raceAt === 'past' ? addDays(today, -3) : versioned.goal.day
  const daysLeft = Math.round((Date.parse(`${day}T12:00:00Z`) - Date.parse(`${today}T12:00:00Z`)) / 86_400_000)
  const weeks = raceWeeks(today, day, kind)
  const monday = addDays(today, -((new Date(`${today}T00:00:00Z`).getUTCDay() + 6) % 7))
  const phase = daysLeft >= 0 ? weeks.find((week) => week.start_date === monday).phase : 'after'
  // from ten days out, but not before the taper week nor, while the race is to come, today
  const taperWeek = weeks.find((week) => week.phase === 'taper') ?? weeks.at(-1)
  const taperStart = [addDays(day, -10), taperWeek.start_date, ...(daysLeft >= 0 ? [today] : [])].sort().at(-1)
  // no time for a trail, nor once the race is past
  const expected = kind !== 'trail' && phase !== 'after' ? PREDICTED_SECONDS[kind] : null
  const target = expected === null ? null : versioned.goal.target_seconds
  const shown = target ?? expected
  const pace = shown === null ? null : Math.round(shown / (ROAD_METRES[kind] / 1000))
  return {
    kind,
    day,
    days_left: daysLeft,
    phase,
    expected_seconds: expected,
    low_seconds: expected === null ? null : expected - 150,
    high_seconds: expected === null ? null : expected + 180,
    target_seconds: target,
    pace,
    passages: pace === null ? [] : RACE_MARKS_KM[kind].map((km) => ({ km, seconds: Math.round(pace * km) })),
    taper_start_date: taperStart,
    weeks,
    preparation: preparationOf(weeks, today, day, monday),
  }
}

const exercise = (code, sets, fields) => ({
  code,
  sets,
  reps: null,
  seconds: null,
  hold_seconds: null,
  reserve: null,
  is_per_side: false,
  load: 'bodyweight',
  rest_seconds: 0,
  ...fields,
})

// Session A knee dominant, B hip dominant, with dumbbells but no heavy load
const STRENGTH_BLOCKS = {
  a: [
    { kind: 'warmup', exercises: [exercise('leg_swings', 1, { reps: 10, is_per_side: true }), exercise('air_squat', 1, { reps: 10 })] },
    { kind: 'plyometric', exercises: [exercise('jump_squat', 3, { reps: 6, rest_seconds: 60 })] },
    {
      kind: 'strength',
      exercises: [
        exercise('bulgarian_split_squat', 3, { reps: 8, is_per_side: true, load: 'dumbbells', reserve: 2, rest_seconds: 90 }),
        exercise('step_up', 2, { reps: 10, is_per_side: true, load: 'dumbbells', reserve: 3, rest_seconds: 60 }),
      ],
    },
    { kind: 'calf', exercises: [exercise('single_leg_calf_raise', 3, { reps: 12, is_per_side: true, rest_seconds: 45 })] },
    { kind: 'core', exercises: [exercise('side_plank', 2, { seconds: 30, is_per_side: true, rest_seconds: 30 })] },
  ],
  b: [
    { kind: 'warmup', exercises: [exercise('hip_raise', 1, { reps: 12, hold_seconds: 2 }), exercise('lateral_band_walk', 1, { reps: 10, is_per_side: true, load: 'bands' })] },
    { kind: 'plyometric', exercises: [exercise('lateral_leap_and_hop', 3, { reps: 5, is_per_side: true, rest_seconds: 60 })] },
    {
      kind: 'strength',
      exercises: [
        exercise('single_leg_deadlift', 3, { reps: 8, is_per_side: true, load: 'dumbbells', reserve: 2, rest_seconds: 90 }),
        exercise('single_leg_hip_raise', 2, { reps: 10, is_per_side: true, hold_seconds: 1, reserve: 3, rest_seconds: 60 }),
      ],
    },
    { kind: 'ankle', exercises: [exercise('t_rotation_balance', 2, { reps: 6, is_per_side: true, rest_seconds: 30 })] },
    { kind: 'core', exercises: [exercise('dead_bug', 2, { reps: 10, is_per_side: true, rest_seconds: 30 })] },
  ],
}

// The fixture's own week, not today's date: A done on a day already behind, B still to come. A session moved
// sits on the day it was moved to, as the server places it; the other runs of the week are not replanned.
// With B put on today by /__mock/strength-b, A is still to come on the week's last day, so B's day narrows A's
// moves.
function simulatedStrength(suggestion) {
  const done = suggestion.week.done_days
  const doneDay = (done[1] ?? done[0])?.day
  const ahead = suggestion.days[1] ?? suggestion.days[0]
  const bToday = strengthB !== 'fixture'
  const session = (slot, day, isDone, reason) => {
    const move = moves.find((m) => m.role === `strength_${slot}`)
    const today = slot === 'b' && bToday
    return {
      slot,
      day: today ? suggestion.day : (move?.day ?? day),
      is_done: today ? strengthB === 'done' : isDone,
      is_heavy: false,
      is_light: false,
      minutes: slot === 'a' ? 35 : 30,
      stage: 'heavy',
      reasons: [{ code: move ? 'moved' : reason, left: null }],
      blocks: STRENGTH_BLOCKS[slot],
    }
  }
  let a
  if (bToday) a = session('a', suggestion.days.at(-1).day, false, 'preferred')
  else if (doneDay) a = session('a', doneDay, true, 'preferred')
  else a = session('a', suggestion.days[0].day, false, 'preferred')
  const sessions = [a, session('b', ahead.day, false, 'after_quality')]
  // The server's rule, not its code: from today to Sunday, no day on or next to a session done or to the other
  // session moved; none once done.
  const nextTo = (day, other) => Math.abs(Date.parse(day) - Date.parse(other)) <= 86_400_000
  for (const s of sessions) {
    const fixed = sessions.filter((o) => o !== s && (o.is_done || o.reasons[0].code === 'moved')).map((o) => o.day)
    s.move_days = s.is_done ? [] : suggestion.days.map((d) => d.day).filter((d) => !fixed.some((f) => nextTo(d, f)))
  }
  return { sessions }
}

// Every field of the server's `SuggestedDay` and `SuggestedSession`, none added: 30 min easy,
// 2 × 10 min at marathon pace 3 min apart, then easy up to 16 km. Without blocks, the body a long run
// had before it could carry them.
function longRun(day, withBlocks) {
  return {
    day,
    is_done: false,
    kind: 'long',
    minutes: 80,
    load: 120,
    optional: false,
    session: withBlocks
      ? { type: 'steady', main: false, reps: 2, rep_seconds: 600, recovery_seconds: 180, pace_slow: 290, pace_fast: 280, warmup_seconds: 1800, cooldown_seconds: 1620, seconds: 4800 }
      : null,
    distance_km: 16,
    km: 16,
    reasons: withBlocks ? [{ code: 'long_steady' }] : [{ code: 'long_basis', recent_km: 14, cap_km: 16 }],
  }
}

// A 40 min easy run, which has no blocks to lay out.
function easyRun(day) {
  return {
    day,
    is_done: false,
    kind: 'easy',
    minutes: 40,
    load: 45,
    optional: false,
    session: null,
    distance_km: null,
    km: 7,
    reasons: [{ code: 'after_session' }],
  }
}

// The fixture's day with a 6 × 2 min done, as proposed and as the labelled laps held it; invented figures.
const HELD_DAY = fixtureStatus?.suggestion?.day ?? null
const HELD_RUN = HELD_DAY && runOf({ day: HELD_DAY, km: 1 })
const heldPlanned = (day) => ({
  day,
  is_done: true,
  kind: 'quality',
  minutes: 45,
  load: 80,
  optional: false,
  session: { type: 'vo2max', main: true, reps: 6, rep_seconds: 120, recovery_seconds: 120, pace_slow: 236, pace_fast: 231, warmup_seconds: 780, cooldown_seconds: 600, seconds: 2700 },
  distance_km: null,
  km: 8.5,
  reasons: [],
})
const HELD_WARMUP = { seconds: 784.2, metres: 2087 }
const HELD_COOLDOWN = { seconds: 512.6, metres: 1333 }
// [metres in 120 s, max heart rate]
const HELD_REPS = [
  [518, 171],
  [512, 175],
  [521, 177],
  [509, 176],
  [515, 179],
  [524, 181],
]
// one recovery walked in part: the cell shows a range of paces, its longest form
const HELD_RECOVERIES = [262, 258, 266, 214, 255]
const heldMetres = (list) => list.reduce((sum, metres) => sum + metres, 0)
const HELD_FAST_METRES = heldMetres(HELD_REPS.map(([metres]) => metres))
const HELD_DISTANCE = HELD_WARMUP.metres + HELD_FAST_METRES + heldMetres(HELD_RECOVERIES) + HELD_COOLDOWN.metres
const HELD_SECONDS = HELD_WARMUP.seconds + 120 * HELD_REPS.length + 120 * HELD_RECOVERIES.length + HELD_COOLDOWN.seconds
const heldDone = { load: 78, minutes: Math.round(HELD_SECONDS / 6) / 10, km: Math.round(HELD_DISTANCE / 100) / 10, hard: true }

// Every field of the server's `ActivityDetail`.
function heldRunDetail() {
  return {
    activity_id: HELD_RUN,
    day: HELD_DAY,
    name: 'Intervals 6 × 2 min',
    sport: 'running',
    sub_sport: 'generic',
    minutes: heldDone.minutes,
    distance: HELD_DISTANCE,
    ascent: 22,
    load: heldDone.load,
    method: 'strap',
    uncertainty: 0.06,
    hr_source: 'strap',
    hr_score: 1,
    speed_score: 1,
    flags: [],
    hard: true,
    race: false,
    is_race: null,
    ignored: false,
    low: 31,
    high: heldDone.load - 31,
    fast_seconds: 120 * HELD_REPS.length,
    fast_metres: HELD_FAST_METRES,
    version: 1,
    critical_pace: 256,
    fast_min_seconds: 10,
    bouts: HELD_REPS.map(([metres, hr], i) => ({
      start: Math.round(HELD_WARMUP.seconds) + 240 * i,
      seconds: 120,
      mean_speed: metres / 120,
      max_speed: metres / 110,
      metres,
      cadence: 182,
      max_hr: hr,
    })),
    session: {
      planned: heldPlanned(HELD_DAY),
      warmup_seconds: HELD_WARMUP.seconds,
      cooldown_seconds: HELD_COOLDOWN.seconds,
      repetitions: HELD_REPS.map(([metres, hr]) => ({ seconds: 120, metres, max_bpm: hr })),
      recoveries: HELD_RECOVERIES.map((metres) => ({ seconds: 120, metres })),
    },
  }
}

function addDays(day, days) {
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

const restDay = (day) => ({
  day,
  is_done: false,
  kind: 'rest',
  minutes: 0,
  load: 0,
  optional: false,
  session: null,
  distance_km: null,
  km: 0,
  reasons: [],
})

function qualityRun(day) {
  return {
    day,
    is_done: false,
    kind: 'quality',
    minutes: 50,
    load: 110,
    optional: false,
    session: { type: 'threshold', main: true, reps: 3, rep_seconds: 480, recovery_seconds: 120, pace_slow: 236, pace_fast: 228, warmup_seconds: 900, cooldown_seconds: 600, seconds: 3000 },
    distance_km: null,
    km: 9.5,
    reasons: [{ code: 'block_main', block: 'threshold' }],
  }
}

// Monday to Sunday: easy, threshold, rest, easy, rest, easy, long.
function planOf(start) {
  const kinds = [easyRun, qualityRun, restDay, easyRun, restDay, easyRun, (day) => longRun(day, false)]
  return kinds.map((plan, index) => heavier(plan(addDays(start, index))))
}

// The server's `SuggestionAhead`: the next week in full, the three after it by the kind of their days and their target.
// The targets round to the ten one up, one down, then up: neither a floor nor a ceiling writes all three.
const OUTLINE_TARGETS = { 2: 226.4, 3: 243.7, 4: 268.9 }
function aheadOf(week) {
  if (ahead === 'pause') return { next: null, outline: [] }
  const start = addDays(week.start, 7)
  const days = planOf(start)
  const sum = (field) => days.reduce((total, day) => total + (day.optional ? 0 : (day[field] ?? 0)), 0)
  return {
    next: {
      week: {
        start,
        target: 480,
        target_why: { code: 'usual', usual: 480, raised: 0 },
        block: 'threshold',
        block_week: 1,
        projected: sum('load'),
        projected_km: sum('km'),
        long_km: 16,
        mode: 'normal',
      },
      days,
    },
    outline: [2, 3, 4].map((n) => {
      const monday = addDays(week.start, 7 * n)
      return {
        start: monday,
        block: 'threshold',
        block_week: n,
        target: OUTLINE_TARGETS[n],
        days: planOf(monday).map(({ day, kind, optional }) => ({ day, kind, optional })),
      }
    }),
  }
}

// Four weeks before the fixture's: the last one kept its plan, the one before it did not, the two before that did,
// and the first one is the week of the first activity.
const PAST_WEEKS = 4
const KEPT = new Set([1, 3, 4])
const PAST_TARGETS = { 4: 380, 3: 320, 1: 470 }

function pastWeek(current, start) {
  const back = Math.round((Date.parse(current) - Date.parse(start)) / (7 * 86_400_000))
  const kept = KEPT.has(back)
  const plan = planOf(start)
  // the first week ran more than its Monday planned, every other week a little less
  const over = back === PAST_WEEKS
  const days = plan.map((planned, index) => {
    const ran = planned.kind !== 'rest'
    const figures = ran
      ? {
          day: planned.day,
          load: planned.load + (over ? 15 : -5),
          minutes: planned.minutes + (over ? 6 : -2),
          km: planned.km + (over ? 1.5 : -0.3),
          hard: planned.kind === 'quality',
        }
      : { day: planned.day, load: 0, minutes: 0, km: 0, hard: false }
    const done = { ...figures, activity_id: runOf(figures) }
    return { date: addDays(start, index), done, planned: kept ? planned : null }
  })
  return {
    start_date: start,
    previous_start_date: back < PAST_WEEKS ? addDays(start, -7) : null,
    days,
    week: kept ? { target: PAST_TARGETS[back], target_why: { code: 'usual', usual: PAST_TARGETS[back], raised: 0 }, block: 'vo2max', block_week: 5 - back, mode: 'normal', long_km: 16 } : null,
    review: kept ? reviewOf(days) : null,
  }
}

// The server's `PastWeekReview`, from the same days: the Monday's plan beside what was run.
function reviewOf(days) {
  const sum = (pick) => days.reduce((total, day) => total + pick(day), 0)
  const long = days.find((day) => day.planned.kind === 'long')
  return {
    km: { planned: sum((day) => day.planned.km), done: sum((day) => day.done.km) },
    sessions: { planned: days.filter((day) => day.planned.kind === 'quality').length, done: days.filter((day) => day.done.hard).length },
    longest_km: { planned: long.planned.km, done: Math.max(...days.map((day) => day.done.km)) },
  }
}

function weekRoute(start) {
  const current = trainingStatus().suggestion?.week?.start
  const monday = new Date(`${start}T00:00:00Z`)
  if (Number.isNaN(monday.getTime()) || monday.getUTCDay() !== 1) {
    return { status: 422, value: { type: 'urn:endurain:error:validation', title: 'validation', status: 422, detail: 'A week starts on a Monday', errors: [] } }
  }
  if (!current || start >= current || start < addDays(current, -7 * PAST_WEEKS)) return problem(404, 'not-found', 'No such week')
  return { status: 200, value: pastWeek(current, start) }
}

// One session on each Tuesday, the quality day of `planOf`, of the first three weeks of the block: repetitions alike,
// named by the session the run followed; repetitions unlike, without `type` as an answer cached before it; then hills,
// which the server gives no distance. The Tuesday of the fourth week is hard with no repetitions read.
const BLOCK_SESSIONS = [
  { repetitions: 6, shortest_seconds: 180, longest_seconds: 180, work_seconds: 1080, work_metres: 5140, max_bpm: 178, type: 'vo2max' },
  { repetitions: 5, shortest_seconds: 175, longest_seconds: 192, work_seconds: 920, work_metres: 4300, max_bpm: 181 },
  { repetitions: 10, shortest_seconds: 38, longest_seconds: 45, work_seconds: 420, work_metres: null, max_bpm: 184 },
]

const validDay = (day) => /^\d{4}-\d{2}-\d{2}$/.test(day) && !Number.isNaN(Date.parse(`${day}T00:00:00Z`))

// The server's `GET /training_status/sessions`, over the block of the past weeks: `BLOCK_SESSIONS` on its first three
// Tuesdays, then its fourth Tuesday as a day that counts as a session. Both days required, 422 reversed or over 26 weeks.
function sessionsRoute(params) {
  const start = params.get('start_date') ?? ''
  const end = params.get('end_date') ?? ''
  if (!validDay(start) || !validDay(end)) return problem(422, 'validation-failed', 'start_date and end_date are days')
  if (start > end) return problem(422, 'validation-failed', 'start_date is after end_date')
  if (Date.parse(end) - Date.parse(start) >= 26 * 7 * 86_400_000) {
    return problem(422, 'validation-failed', 'the range must not exceed 26 weeks')
  }
  const current = trainingStatus().suggestion?.week?.start
  const lines = []
  if (current) {
    const first = addDays(current, -7 * PAST_WEEKS)
    BLOCK_SESSIONS.forEach((session, i) => {
      const date = addDays(first, 7 * i + 1)
      lines.push({ kind: 'repetitions', activity_id: runOf({ day: date, km: 1 }), date, type: null, ...session })
    })
    const hard = pastWeek(current, addDays(first, 21)).days[1].done
    lines.push({ kind: 'hard_day', activity_id: hard.activity_id, date: hard.day, duration_minutes: hard.minutes, distance_km: hard.km })
  }
  const items = lines.filter((line) => line.date >= start && line.date <= end)
  const pageNumber = Number(params.get('page_number') ?? 1)
  const numRecords = Number(params.get('num_records') ?? 25)
  const shown = items.slice((pageNumber - 1) * numRecords, pageNumber * numRecords)
  const next = pageNumber * numRecords < items.length ? pageNumber + 1 : null
  return { status: 200, value: { items: shown, total: items.length, page: pageNumber, num_records: numRecords, next } }
}

// The kilometres and load a list of planned days comes to, an optional day left out, as the server projects a week.
const plannedOf = (days) => ({
  km: days.reduce((total, day) => total + (day.optional ? 0 : (day.km ?? 0)), 0),
  load: days.reduce((total, day) => total + (day.optional ? 0 : (day.load ?? 0)), 0),
})
const AHEAD_BLOCKS = ['threshold', 'hills', 'vo2max']

// The server's `planning`, from the first of the past weeks to the race week, or without a race to the week after the
// outlined ones: a finished week as `pastWeek` ran it and planned as its Monday kept it, this week as the suggestion
// has it, a week ahead as `planOf` lays it out, never at the target of the outline; during a pause it ends this week.
// The first week ran more than planned and the one two back kept no plan; the race shows in its week.
function planningOf(suggestion) {
  const current = suggestion.week.start
  const goal = suggestion.goal
  const first = addDays(current, -7 * PAST_WEEKS)
  const toRace = goal && goal.phase !== 'after' && goal.weeks?.length
  const end = toRace ? goal.weeks.at(-1).start_date : addDays(current, 7 * 5)
  const last = ahead === 'pause' ? current : end < addDays(current, 7 * 52) ? end : addDays(current, 7 * 52)
  const raceMonday = goal?.day ? addDays(goal.day, -((new Date(`${goal.day}T00:00:00Z`).getUTCDay() + 6) % 7)) : null
  const tenth = (km) => Math.round(km * 10) / 10
  const weeks = []
  for (let start = first, n = -PAST_WEEKS; start <= last; start = addDays(start, 7), n += 1) {
    const week = {
      start_date: start,
      phase: goal?.weeks?.find((w) => w.start_date === start)?.phase ?? null,
      race: null,
      is_paused: false,
    }
    if (n < 0) {
      const past = pastWeek(current, start)
      const planned = past.week ? plannedOf(past.days.map((day) => day.planned)) : null
      Object.assign(week, {
        block: 'vo2max',
        block_week: PAST_WEEKS + 1 + n,
        done_km: tenth(past.days.reduce((total, day) => total + day.done.km, 0)),
        done_load: past.days.reduce((total, day) => total + day.done.load, 0),
        planned_km: planned && tenth(planned.km),
        planned_load: planned && planned.load,
        long_km: null,
      })
    } else if (n === 0) {
      const done = [...suggestion.week.done_days, ...(suggestion.done_today ? [suggestion.done_today] : [])]
      Object.assign(week, {
        block: suggestion.week.block ?? 'hills',
        block_week: suggestion.week.block_week ?? 1,
        done_km: tenth(done.reduce((total, day) => total + day.km, 0)),
        done_load: done.reduce((total, day) => total + day.load, 0),
        planned_km: suggestion.week.projected_km ?? null,
        planned_load: suggestion.week.projected ?? null,
        long_km: suggestion.week.long_km ?? null,
      })
    } else {
      const planned = plannedOf(planOf(start))
      Object.assign(week, {
        block: AHEAD_BLOCKS[Math.floor((n - 1) / 4) % 3],
        block_week: ((n - 1) % 4) + 1,
        done_km: null,
        done_load: null,
        planned_km: tenth(planned.km),
        planned_load: planned.load,
        long_km: 16,
      })
    }
    if (start === raceMonday) {
      const metres = goal.distance_m ?? ROAD_METRES[goal.kind] ?? 20_000
      week.race = heavier({ km: tenth(metres / 1000), load: 260 })
    }
    weeks.push(week)
  }
  return { weeks }
}

function trainingStatus() {
  if (noActivity) {
    return {
      generated_at: new Date().toISOString(),
      activities_total: 0,
      activities_pending: 0,
      analysing: false,
      engine_version: fixtureStatus?.engine_version ?? 1,
      status: { code: 'insufficient_data', reasons: ['no_activity'], confidence: 'low', caution: false, tone: 'ok' },
    }
  }
  if (FIXTURE && existsSync(FIXTURE)) {
    const status = JSON.parse(readFileSync(levelKnown ? FIXTURE : UNKNOWN_FIXTURE, 'utf8'))
    status.generated_at = new Date().toISOString()
    if (status.suggestion) {
      // the run of a day is the mock's own, whatever the fixture holds: the checks open it by `runOf`
      for (const done of status.suggestion.week?.done_days ?? []) done.activity_id = runOf(done)
      const ranToday = status.suggestion.done_today
      if (ranToday) ranToday.activity_id = runOf({ day: status.suggestion.day, ...ranToday })
      status.suggestion.moves = moves
      if (levelKnown) status.suggestion.goal = suggestionGoal(status.suggestion.day)
      if (todayRun === 'held') {
        status.suggestion.days[0] = heldPlanned(status.suggestion.day)
        status.suggestion.done_today = { ...heldDone, activity_id: runOf({ day: status.suggestion.day, ...heldDone }) }
      } else if (todayRun !== 'fixture') {
        status.suggestion.days[0] =
          todayRun === 'easy' ? easyRun(status.suggestion.day) : longRun(status.suggestion.day, todayRun === 'long-blocks')
        // a run recorded today would show the day as done and hide its pace
        status.suggestion.done_today = null
      }
      // the mock does not plan: the week carries the state of mind stored, its target stays the fixture's
      if (status.suggestion.week) status.suggestion.week.intent = versioned.intent.intent
      if (levelKnown) status.suggestion.ahead = aheadOf(status.suggestion.week)
      if (heavy) {
        const week = status.suggestion.week
        week.done_days = week.done_days.map(heavier)
        if (week.projected_km != null) week.projected_km *= 3
        if (week.projected != null) week.projected *= 4
      }
    }
    // the strength sessions are the mock's own, whatever the fixture holds: the checks assert the blocks of
    // `STRENGTH_BLOCKS` and move B by /__mock/strength-b
    if (status.suggestion) status.suggestion.strength = simulatedStrength(status.suggestion)
    status.planning = status.suggestion?.week ? planningOf(status.suggestion) : null
    // each run shows its flags as last written, with their version; a run kept out is listed as such
    for (const summary of runSummaries(status)) Object.assign(summary, record(`activity/${summary.activity_id}`))
    if (status.predictions) {
      const ignored = new Map(runSummaries(status).filter((s) => s.ignored).map((s) => [s.activity_id, s]))
      status.predictions.ignored = [...ignored.values()]
    }
    // the ratings written here show in the status, as the server's engine reads them
    const series = status.recovery?.series
    for (const { date, rating } of Object.values(versioned).filter((r) => 'date' in r)) {
      if (!series?.fatigue) break
      series.fatigue = series.fatigue.filter((point) => point.day !== date)
      if (rating !== null) series.fatigue.push({ day: date, value: rating })
    }
    return status
  }
  return {
    generated_at: new Date().toISOString(),
    activities_total: 3,
    activities_pending: 0,
    analysing: false,
    engine_version: 1,
    status: 'insufficient',
  }
}

// The runs of the loaded status, filtered and paged like the server's search. The server ignores an
// unknown parameter, so the mock refuses `search` itself: an app still sending it fails here, not silently.
function runSearch(params) {
  if (params.has('search')) return problem(422, 'validation', 'unknown parameter search')
  const status = trainingStatus()
  const byId = new Map([...(status.activities ?? []), ...(status.races ?? [])].map((s) => [s.activity_id, s]))
  const needle = (params.get('name_contains') ?? '').toLowerCase()
  const start = params.get('start_date') ?? ''
  const end = params.get('end_date') ?? ''
  const runs = [...byId.values()]
    .filter((s) => s.sport === 'running' && s.name.toLowerCase().includes(needle))
    .filter((s) => (!start || s.day >= start) && (!end || s.day <= end))
    .sort((a, b) => b.day.localeCompare(a.day) || String(b.activity_id).localeCompare(String(a.activity_id)))
  const pageNumber = Number(params.get('page_number') ?? 1)
  const numRecords = Number(params.get('num_records') ?? 25)
  const items = runs.slice((pageNumber - 1) * numRecords, pageNumber * numRecords)
  const next = pageNumber * numRecords < runs.length ? pageNumber + 1 : null
  return { status: 200, value: { items, total: runs.length, page: pageNumber, num_records: numRecords, next } }
}

const problem = (status, name, detail) => ({
  status,
  value: { type: `urn:endurain:error:${name}`, title: name, status, detail },
})

function mobileTokens() {
  tokenCount += 1
  refreshToken = `rt-${tokenCount}`
  return {
    next_step: 'tokens',
    session_id: SESSION_ID,
    access_token: `at-${tokenCount}`,
    refresh_token: refreshToken,
    token_type: 'bearer',
    expires_in: 900,
    refresh_token_expires_in: 604800,
    device_id: DEVICE_ID,
  }
}

// the v0.21 backend in mobile mode: PKCE login, session exchange, refresh token in the body
function api(method, path, body, headers) {
  const authed = /^Bearer at-/.test(headers.authorization ?? '')
  const route = `${method} ${path.split('?')[0]}`
  const json = (value, status = 200) => ({ status, value })
  let m

  if (route === 'GET /public/server-settings') return json(serverSettings)
  if (route === 'POST /auth/login') {
    if (headers['x-client-type'] !== 'mobile') return problem(400, 'invalid-input', 'expected mobile client')
    const form = new URLSearchParams(body)
    if (!form.get('code_challenge') || form.get('code_challenge_method') !== 'S256') {
      return problem(422, 'validation', 'PKCE fields are required from a mobile client')
    }
    if (form.get('password') !== 'secret') return problem(401, 'invalid-credentials', 'Invalid credentials')
    pendingChallenge = form.get('code_challenge')
    return json({ next_step: 'exchange', session_id: SESSION_ID, device_id: DEVICE_ID })
  }
  if (route === `POST /auth/sessions/${SESSION_ID}/tokens`) {
    const verifier = JSON.parse(body || '{}').code_verifier ?? ''
    const challenge = createHash('sha256').update(verifier).digest('base64url')
    if (!pendingChallenge || challenge !== pendingChallenge) return problem(400, 'invalid-input', 'verifier mismatch')
    pendingChallenge = null
    return json(mobileTokens())
  }
  if (route === 'POST /auth/refresh') {
    const sent = JSON.parse(body || '{}').refresh_token
    if (sent !== refreshToken) return problem(401, 'session-ended', 'bad refresh token')
    return json(mobileTokens())
  }
  if (route === 'POST /auth/logout') return json({ idp_logout_url: null })
  if (route === 'GET /public/onboarding') return json({ onboarding_required: false })
  if (path.startsWith('/public/')) return json(null)
  if (!authed) return problem(401, 'invalid-token', 'Access token missing')

  if (route === 'GET /profile') return json(versioned.profile)
  if (route === 'PATCH /profile') {
    // the server takes every field of the profile; the mock keeps the two the training status reads
    const sent = JSON.parse(body || '{}')
    const kept = Object.fromEntries(['birthdate', 'max_heart_rate'].filter((f) => f in sent).map((f) => [f, sent[f]]))
    const answer = versionedWrite('profile', headers, JSON.stringify(kept))
    return answer.status === 200 ? { ...answer, headers: { ETag: `"${answer.value.version}"` } } : answer
  }
  if (route === 'GET /activities/feed') {
    return json({ items: activities, next_cursor: null, num_records: 25, users: { [USER_ID]: { id: USER_ID, name: profile.name, username: profile.username, photo_path: profile.photo_path } } })
  }
  if (route === 'GET /activities' || route === `GET /users/${USER_ID}/activities`) return json(page(activities))
  if (route === 'GET /activities/types') return json({ run: 'Run' })
  if ((m = route.match(/^GET \/activities\/([0-9a-f-]{36})\/detail$/))) {
    const found = activities.find((a) => a.id === m[1])
    if (!found) return problem(404, 'not-found', 'not found')
    return json({ activity: found, laps: page([]), sets: page([]), workout_steps: page([]), owner: { id: USER_ID, name: profile.name, username: profile.username, photo_path: null } })
  }
  if ((m = route.match(/^(GET|PATCH) \/activities\/([0-9a-f-]{36})$/))) {
    const found = activities.find((a) => a.id === m[2])
    if (!found) return problem(404, 'not-found', 'not found')
    if (m[1] === 'PATCH') Object.assign(found, JSON.parse(body), { version: found.version + 1 })
    return json(found)
  }
  if ((m = route.match(/^GET \/activities\/([0-9a-f-]{36})\/streams$/))) return json(page(streams(m[1])))
  if (/^GET \/activities\/[0-9a-f-]{36}\/(laps|workout-steps|sets|media)$/.test(route)) return json(page([]))
  // no activity is locked on a track lane
  if (/^GET \/activities\/[0-9a-f-]{36}\/track-lock$/.test(route)) return json(null)
  if ((m = route.match(/^GET \/activities\/([0-9a-f-]{36})\/track-lock\/eligibility$/))) {
    if (!activities.some((a) => a.id === m[1])) return problem(404, 'not-found', 'not found')
    return json({ eligible: true })
  }
  if (route === `GET /users/${USER_ID}/activities/stats`) return json({})
  if (route === 'GET /training_status') return json(trainingStatus())
  // the day is in the path: the old route is gone, as on the server
  if ((m = route.match(/^(GET|PUT) \/training_status\/fatigue\/(\d{4}-\d{2}-\d{2})$/))) {
    const key = `fatigue/${m[2]}`
    return m[1] === 'GET' ? json(record(key)) : versionedWrite(key, headers, body)
  }
  if (path.split('?')[0].startsWith('/training_status/fatigue')) return problem(404, 'not-found', 'Not Found')
  if ((m = route.match(/^GET \/training_status\/weeks\/([^/]+)$/))) return weekRoute(m[1])
  if (route === 'GET /training_status/sessions') return sessionsRoute(new URLSearchParams(path.split('?')[1] ?? ''))
  if (route === 'GET /training_status/settings') return json(versioned.settings)
  if (route === 'PUT /training_status/settings') return versionedWrite('settings', headers, body)
  if (route === 'GET /training_status/goal' || route === 'PUT /training_status/goal') {
    // a race run three days ago is read back with that day, which a write could not set
    const read = raceAt === 'past' ? { ...versioned.goal, day: addDays(fixtureStatus?.suggestion?.day, -3) } : versioned.goal
    const answer = method === 'GET' ? json(read) : versionedWrite('goal', headers, body, goalRefused)
    return answer.status === 200 ? { ...answer, headers: { ETag: `"${answer.value.version}"` } } : answer
  }
  if (route === 'GET /training_status/declared-level' || route === 'PUT /training_status/declared-level') {
    const key = 'declared-level'
    const answer = method === 'GET' ? json(versioned[key]) : versionedWrite(key, headers, body, levelRefused)
    return answer.status === 200 ? { ...answer, headers: { ETag: `"${answer.value.version}"` } } : answer
  }
  if (route === 'GET /training_status/intent' || route === 'PUT /training_status/intent') {
    const answer = method === 'GET' ? json(versioned.intent) : versionedWrite('intent', headers, body, intentRefused)
    return answer.status === 200 ? { ...answer, headers: { ETag: `"${answer.value.version}"` } } : answer
  }
  if (route === 'GET /training_status/focus' || route === 'PUT /training_status/focus') {
    const answer = method === 'GET' ? json(versioned.focus) : versionedWrite('focus', headers, body, focusRefused)
    return answer.status === 200
      ? { ...answer, value: focusRead(answer.value), headers: { ETag: `"${answer.value.version}"` } }
      : answer
  }
  if (route === 'GET /training_status/activities') return runSearch(new URLSearchParams(path.split('?')[1] ?? ''))
  if (HELD_RUN && route === `GET /training_status/activities/${HELD_RUN}`) return json(heldRunDetail())
  if (/^GET \/training_status\/activities\//.test(route)) return problem(404, 'not-found', 'not analysed')
  if ((m = route.match(/^PUT \/training_status\/activities\/([0-9a-f-]{36})\/(race|effort)$/))) {
    const answer = versionedWrite(`activity/${m[1]}`, headers, body)
    if (answer.status !== 200) return answer
    const { is_race, ignored, version } = answer.value
    return json(m[2] === 'race' ? { activity_id: m[1], is_race, version } : { activity_id: m[1], ignored, version })
  }
  // the week plan: preferred days versioned like the server does, moves kept in memory
  if (route === 'GET /training_status/session-days') return json(sessionDays)
  if (route === 'PUT /training_status/session-days') {
    if (headers['if-match'] !== `"${sessionDays.version}"`) return problem(412, 'precondition-failed', 'stale')
    sessionDays = { ...JSON.parse(body), version: sessionDays.version + 1 }
    return json(sessionDays)
  }
  if (route === 'GET /training_status/strength-settings') return json(versioned['strength-settings'])
  if (route === 'PUT /training_status/strength-settings') return versionedWrite('strength-settings', headers, body)
  if (route === 'POST /training_status/moves') {
    const move = { id: uuid(9000 + ++moveCount), ...JSON.parse(body) }
    if (!MOVE_ROLES.includes(move.role)) return problem(422, 'validation', `unknown role ${move.role}`)
    moves = [...moves.filter((m) => m.role !== move.role), move]
    return json(move, 201)
  }
  if ((m = route.match(/^POST \/training_status\/moves\/([0-9a-f-]{36})\/cancel$/))) {
    moves = moves.filter((move) => move.id !== m[1])
    return { status: 204, value: undefined }
  }
  // pull to refresh: a provider pull that finishes at once with nothing new
  if (route === 'POST /activities/refresh') {
    return json({ id: REFRESH_JOB, kind: 'activity_refresh', status: 'queued', created_at: new Date().toISOString(), finished_at: null, activity_ids: [] }, 202)
  }
  if (route === `GET /jobs/${REFRESH_JOB}`) {
    return json({ id: REFRESH_JOB, kind: 'activity_refresh', status: 'succeeded', created_at: new Date().toISOString(), finished_at: new Date().toISOString(), activity_ids: [] })
  }
  // the watch send of a day: a queued job, then the same session already on the calendar; every send stays current
  if (route === 'POST /garmin/workouts') {
    const { date, kind } = JSON.parse(body)
    if (!WORKOUT_KINDS.includes(kind) || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return problem(422, 'validation', `bad send ${body}`)
    if (watchSends.has(`${date}/${kind}`)) return { status: 204, value: undefined }
    watchSends.set(`${date}/${kind}`, { id: uuid(8000 + ++sendCount), date, kind, state: 'current' })
    return json({ id: WORKOUT_JOB, kind: 'garmin_sync_workout', status: 'queued', created_at: new Date().toISOString(), finished_at: null }, 202)
  }
  if (route === 'GET /garmin/workouts') return json(page([...watchSends.values()]))
  if ((m = route.match(/^DELETE \/garmin\/workouts\/([0-9a-f-]{36})$/))) {
    const key = [...watchSends].find(([, sent]) => sent.id === m[1])?.[0]
    if (!key) return problem(404, 'not-found', 'no such send')
    watchSends.delete(key)
    return json({ id: WORKOUT_JOB, kind: 'garmin_sync_workout', status: 'queued', created_at: new Date().toISOString(), finished_at: null }, 202)
  }
  if (route === `GET /jobs/${WORKOUT_JOB}`) {
    if (workoutJobHeld) return json({ id: WORKOUT_JOB, kind: 'garmin_sync_workout', status: 'running', created_at: new Date().toISOString(), finished_at: null })
    return json({ id: WORKOUT_JOB, kind: 'garmin_sync_workout', status: 'succeeded', created_at: new Date().toISOString(), finished_at: new Date().toISOString() })
  }
  if (route === 'GET /notifications/unread-count') return json({ count: 0 })
  if (route === 'GET /health/targets') return json({ id: uuid(7), user_id: USER_ID, weight: null, steps: null, sleep: null })
  if (route === 'GET /health/stats/daily') return json(null)
  if (route === 'POST /ws/ticket') return problem(404, 'not-found', 'no realtime in the mock')
  // Anything else that lists: an empty page. A route the mock forgot answers it too, with 200: a check that reads one
  // passes for a wrong reason, so every route a check relies on is listed above.
  if (method === 'GET') return json(page([]))
  return json({})
}

function forward(req, res, url) {
  const target = new URL(url.pathname + url.search, BACKEND)
  const upstream = httpRequest(
    target,
    { method: req.method, headers: { ...req.headers, host: target.host, origin: BACKEND } },
    (answer) => {
      res.writeHead(answer.statusCode ?? 502, answer.headers)
      answer.pipe(res)
    },
  )
  upstream.on('error', () => res.writeHead(502).end())
  req.pipe(upstream)
}

function handle(req, res) {
  const url = new URL(req.url, `http://${req.headers.host}`)

  if (url.pathname === '/__mock/mode') {
    mode = url.searchParams.get('m') ?? 'ok'
    res.end(mode)
    return
  }
  if (url.pathname === '/__mock/today-run') {
    todayRun = url.searchParams.get('kind') ?? 'fixture'
    // a new day to run: nothing of it is on the watch yet
    for (const [key, sent] of watchSends) if (sent.kind === 'run') watchSends.delete(key)
    res.end(todayRun)
    return
  }
  if (url.pathname === '/__mock/workout-job') {
    workoutJobHeld = url.searchParams.get('hold') === '1'
    res.end(String(workoutJobHeld))
    return
  }
  if (url.pathname === '/__mock/strength-b') {
    strengthB = url.searchParams.get('day') ?? 'fixture'
    for (const [key, sent] of watchSends) if (sent.kind !== 'run') watchSends.delete(key)
    res.end(strengthB)
    return
  }
  if (url.pathname === '/__mock/level') {
    levelKnown = url.searchParams.get('known') !== '0'
    res.end(String(levelKnown))
    return
  }
  if (url.pathname === '/__mock/no-activity') {
    noActivity = url.searchParams.get('on') === '1'
    res.end(String(noActivity))
    return
  }
  if (url.pathname === '/__mock/heavy') {
    heavy = url.searchParams.get('on') === '1'
    res.end(String(heavy))
    return
  }
  if (url.pathname === '/__mock/race') {
    raceAt = url.searchParams.get('at') ?? 'stored'
    res.end(raceAt)
    return
  }
  if (url.pathname === '/__mock/ahead') {
    ahead = url.searchParams.get('m') ?? 'weeks'
    res.end(ahead)
    return
  }
  // an account that never saved its level, as the server reads a missing row; the start stays "saved once"
  if (url.pathname === '/__mock/level-never-saved') {
    versioned['declared-level'] = { race_kind: null, race_seconds: null, race_day: null, vma_kmh: null, vma_day: null, version: 0 }
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify(versioned['declared-level']))
    return
  }
  // another device wrote: the record takes the fields sent and moves to its next version
  if (url.pathname === '/__mock/advance') {
    const chunks = []
    req.on('data', (chunk) => chunks.push(chunk))
    req.on('end', () => {
      const key = url.searchParams.get('key') ?? ''
      const stored = record(key)
      if (!stored) return void res.writeHead(404).end(`no versioned record '${key}'`)
      const changes = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}')
      versioned[key] = { ...stored, ...changes, version: stored.version + 1 }
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(versioned[key]))
    })
    return
  }
  if (url.pathname === '/__mock/record') {
    const stored = record(url.searchParams.get('key') ?? '')
    if (!stored) return void res.writeHead(404).end('no such versioned record')
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify(stored))
    return
  }
  if (url.pathname === '/__mock/log') {
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify(log))
    return
  }

  const backendPath = url.pathname.startsWith('/api/v1')
  if (backendPath) {
    if (mode === 'refuse') return void req.socket.destroy()
    if (mode === 'hang') return
    if (req.method === 'OPTIONS') return void res.writeHead(204, corsHeaders(req)).end()
  }

  // images the backend serves itself, both behind a signed token: map preview and avatar
  if (/^\/api\/v1\/activities\/[0-9a-f-]{36}\/thumbnail$/.test(url.pathname) && !BACKEND) {
    log.push({ method: req.method, path: url.pathname.slice('/api/v1'.length) + url.search, body: '', headers: req.headers, at: Date.now() })
    if (!url.searchParams.get('t')) return void res.writeHead(404, { ...SECURITY_HEADERS, ...corsHeaders(req) }).end()
    res.writeHead(200, {
      'Content-Type': 'image/webp',
      'Cache-Control': 'private, max-age=3600',
      ...SECURITY_HEADERS,
      ...corsHeaders(req),
    })
    return void res.end(THUMBNAIL)
  }
  if (/^\/api\/v1\/users\/[0-9a-f-]{36}\/photo$/.test(url.pathname) && !BACKEND) {
    if (!url.searchParams.get('t')) return void res.writeHead(404, { ...SECURITY_HEADERS, ...corsHeaders(req) }).end()
    res.writeHead(200, {
      'Content-Type': 'image/png',
      'Cache-Control': 'private, max-age=3600',
      ...SECURITY_HEADERS,
      ...corsHeaders(req),
    })
    return void res.end(readFileSync(join(DIST, 'favicon-32x32.png')))
  }

  if (url.pathname.startsWith('/api/v1')) {
    if (BACKEND) {
      log.push({ method: req.method, path: url.pathname.slice('/api/v1'.length) + url.search, body: '', headers: req.headers, at: Date.now() })
      return void forward(req, res, url)
    }
    const chunks = []
    req.on('data', (chunk) => chunks.push(chunk))
    req.on('end', () => {
      const body = Buffer.concat(chunks).toString('utf8')
      const path = url.pathname.slice('/api/v1'.length) + url.search
      const entry = { method: req.method, path, body: req.method === 'GET' ? '' : body, headers: req.headers, at: Date.now() }
      log.push(entry)
      const { status, value, headers } = api(req.method, path, body, req.headers)
      entry.status = status
      res.writeHead(status, {
        'Content-Type': status >= 400 ? 'application/problem+json' : 'application/json',
        ...headers,
        ...SECURITY_HEADERS,
        ...corsHeaders(req),
      })
      res.end(status === 204 ? undefined : JSON.stringify(value))
    })
    return
  }

  let file = join(DIST, decodeURIComponent(url.pathname))
  if (!file.startsWith(DIST)) return void res.writeHead(403).end()
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
  if (!existsSync(file)) return void res.writeHead(404).end('not found')
  res.writeHead(200, { 'Content-Type': MIME[extname(file)] ?? 'application/octet-stream' })
  res.end(readFileSync(file))
}

createServer(handle).listen(PORT, () => console.log(`mock server on http://localhost:${PORT} (dist: ${DIST})`))
createServer(handle).listen(API_PORT, () => console.log(`same API on http://127.0.0.1:${API_PORT} (another site)`))
