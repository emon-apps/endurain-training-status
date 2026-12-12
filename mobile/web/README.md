# Endurain Android: web layer

The page that runs inside the Capacitor webview. It is the upstream Endurain
frontend (Vue 3, Vite, Tailwind, TanStack Query) with a thin mobile layer on top:

- the server address is asked on first launch and kept on the phone;
- login uses the backend's **mobile** mode of Endurain v0.21 (`X-Client-Type: mobile`): PKCE
  login, session exchange, no cookie; the refresh token is kept in Capacitor Preferences and
  sent in the body of `/auth/refresh`;
- every JSON `GET` is kept in IndexedDB and served from there first
  (stale-while-revalidate), so the app opens at once and works without the server;
- a few simple edits made offline are queued and sent when the server is back;
- a phone shell: top bar with sync state, bottom navigation, pull to refresh.

Licence: AGPL-3.0-or-later, like Endurain.

## Build

```sh
cd web
npm ci
npm run build        # -> web/dist/ (index.html + relative ./assets), the Capacitor webDir
npm run type-check   # vue-tsc
```

`ENDURAIN_FRONTEND` points at the upstream frontend folder (the one holding `src/` and
`package.json`). Default: `../../frontend`, the frontend of this repository. The layer follows the v0.21 API.

```sh
ENDURAIN_FRONTEND=/some/other/checkout/frontend npm run build
```

Without node on the host, `scripts/dx.sh` runs the same commands in Docker
(`scripts/dx.sh npm ci`, `scripts/dx.sh npm run build`). It mounts `web/` and the
frontend at their host paths.

> **`npm ci` from the registry has not been tried.** So far `node_modules` was put together from
> the frontend's installed modules plus an offline install of Capacitor and idb-keyval, and
> `package-lock.json` is the frontend's lock file rewritten by that install. If `npm ci` fails
> for you, please open an issue.

`.npmrc` sets `legacy-peer-deps=true`: npm 11 refused the Capacitor peer ranges during that
offline install. It can probably go once `npm install` has run against the registry.

### How upstream is consumed

`scripts/sync-upstream.mjs` runs before `build`, `dev` and `type-check`. It mirrors
`$ENDURAIN_FRONTEND/src`, `public/`, `env.d.ts` and `package.json` into `web/upstream/` (wiped each time,
git-ignored, never edited) and writes `upstream/UPSTREAM.json` (path, version, commit when
visible). The mirror exists only so that upstream files resolve their npm packages from
`web/node_modules`; nothing of upstream is committed here. The script also warns when
upstream's dependencies differ from `web/package.json`.

`vite.config.ts` then:

- aliases `@` to `upstream/src` (upstream's own alias) and `~` to `web/src`;
- swaps the modules listed in `OVERRIDES`;
- applies the one-line `PATCHES`; the build **fails** if a pattern is no longer found.

### Upstream touchpoints (check these after an upstream update)

Replaced modules:

| Upstream module | Replaced by | Why |
| --- | --- | --- |
| `src/services/http.ts` | `src/overrides/http.ts` | Offline cache, outbox, mobile auth. Must keep the same exports: `API_BASE_URL`, `HttpError`, `apiFetch`. |
| `src/main.ts` | `src/main.ts` + `src/boot.ts` | Server setup before start; same start sequence otherwise. Not swapped, simply not imported. |
| `src/App.vue` | `src/shell/MobileApp.vue` | Phone shell. Not swapped, simply not imported. |
| `src/features/trainingStatus/components/WeekCalendarButton.vue` | `src/overrides/WeekCalendarButton.vue` | The shell cannot hand a file to Android: the empty component offers no download. Must keep the same prop: `suggestion`. |
| `src/components/layout/AppNavbar.vue`, `AppBottomNav.vue` | `src/shell/TopBar.vue`, `BottomNav.vue` | Sync state, 5 tabs incl. training status. Not imported. |
| `index.html`, `vite.config.ts` | own files | No `env.js`, no PWA service worker, no CSP meta (it would block the user's server), `base: './'`. |

Build-time patches:

| File | Change | Why |
| --- | --- | --- |
| `src/router/index.ts` | `createWebHistory(...)` -> `createWebHashHistory()` | The page is served from files; `/activity/12` does not exist on disk. |
| `src/features/core/services/updateCheck.ts` | the two `fetch` calls to api.github.com are disabled | No third-party request from the phone. |

Upstream code the layer calls by name (type-check catches a rename):
`authTokens`, `runtime`, `sessionExpiry`, the auth store, `useToasts`, `useTheme`, the i18n
module, `plugins/vueQuery`, and the service functions listed in `src/offline/prefetch.ts`.

Assumptions about the backend (v0.21 mobile mode), all in `src/overrides/http.ts` and
`src/offline/net.ts`:

- `POST /auth/login` (form) must carry `code_challenge` + `code_challenge_method=S256`; it
  answers `next_step: "exchange" | "mfa" | "password_change"`;
- `POST /auth/sessions/{session_id}/tokens` with `{code_verifier}` gives the tokens
  (`next_step: "tokens"`, `refresh_token` in the body); the layer strips the refresh token
  before upstream sees the answer, because upstream only accepts a web token answer;
- `/auth/mfa/verify` and `/auth/password-change` go through the same path (an `exchange`
  answer is traded with the verifier kept from the login);
- `POST /auth/refresh` and `POST /auth/logout` take `{refresh_token}` in the body;
- errors are problem documents: `urn:endurain:error:invalid-token` triggers one refresh and
  a retry, `...:session-ended` (or a 401 on refresh) ends the session,
  `...:mfa-enrolment-required` opens upstream's enrolment page;
- the `device_id` the server returns is kept and sent back as `X-Device-Id`;
- `/public/server-settings` is the "is the server there" probe.

Offline edits are an allow-list in `src/offline/outbox.ts`: a day's fatigue rating
(`PUT /training_status/fatigue/{day}`, queued with the `If-Match` version of that day's rating;
a second rating of the same day made offline replaces the one waiting, so one write goes out),
activity edit (`PATCH /activities/{id}`, queued with its `If-Match` version) and a new weight
entry (`POST /health/weight`). A versioned edit is refused by the server, and dropped with a
message, if the record changed meanwhile. Each rule mirrors one upstream service call and its
cached answers.

## How it behaves

- **Reads.** A cached answer is returned at once. If it is older than 20 s and the server is
  reachable, it is refreshed in the background, and the page re-reads its data when the
  answer changed. Unknown data is asked directly (4 s to connect, 25 s once the server is
  known to be there). After a write, shown data is re-asked before being served.
- **Reachability.** A small public request (`/public/server-settings`, 4 s) decides. It runs
  at start, on network change, on app resume, every 20 s while away, and on manual refresh.
- **Writes.** Online: sent as usual. Offline: allow-listed edits go to the outbox and are
  shown optimistically; everything else fails with a "needs the server" toast. Pages that
  only make sense with the server (integrations, import, security, users, server
  settings) are greyed out while offline.
- **Prefetch.** After login and on each reconnect (at most every 30 min, or from
  Menu > Application): training status, its easy heart rate setting, the strength settings,
  the state of mind, the session days, the race and today's fatigue rating, the last 75
  activities in the feed, detail, streams, laps of the latest 30, health, gear, profile.
  One request at a time, 120 ms apart. The heavy part of an activity (streams, laps) is
  downloaded once; later it is only refreshed when the activity is opened.
- **Storage.** Answers up to 12 MB each, 150 MB in total, least recently used and largest
  first out. Map tiles are not mirrored; offline the track is drawn without a background.
- **Images from the server** (map previews of the feed, avatars, activity photos, login
  photo). The backend answers everything with `Cross-Origin-Resource-Policy: same-site`,
  and the page lives on `https://localhost`, another site: the webview refuses a plain
  `<img src="https://server/...">` (broken-image icon), while `fetch` goes through native
  HTTP and is not concerned. `src/offline/media.ts` therefore watches every `<img>` whose
  address is on the server, fetches the picture, keeps it in IndexedDB (4 MB each, 80 MB in
  total, least recently used first out) and shows it from a blob URL. The same copy serves
  offline; it is refreshed after a day when the server is there. Signed addresses
  (`...?t=<token>`) are keyed without the token, which changes while the picture does not.
  The prefetch also fetches the previews and photos of the feed. Pictures on another host
  (remote object storage) are left to the webview and are not kept.
- **Logout** removes the session, the cache, the images and the outbox. A server-side
  session expiry (refresh token refused) sends back to login but keeps the cache.

## New strings

`src/locales/messages/{en,fr}.json`, merged under `mobile.*` into upstream's vue-i18n
instance (`src/locales/index.ts`). Other languages fall back to English.

## Dependencies added to upstream's

| Package | Licence | Use |
| --- | --- | --- |
| `@capacitor/core`, `app`, `network`, `preferences`, `status-bar`, `splash-screen` (7.x) | MIT | native bridge |
| `@capacitor/filesystem`, `browser`, `haptics` (7.x) | MIT | installed for the shell, not used by the web code yet |
| `@capacitor/local-notifications` 7.x | MIT | daily reminder of the session of the day |
| `idb-keyval` 6.x | Apache-2.0 | IndexedDB key/value store |

Everything else is upstream's dependency list (Vue, vue-router, pinia, TanStack Query,
vue-i18n, reka-ui, Tailwind, lucide, chart.js, leaflet, marked, DOMPurify, Inter via
fontsource: MIT / Apache-2.0 / ISC / BSD-2 / OFL / MPL-2.0-or-Apache for DOMPurify), all
compatible with AGPL-3.0. Fonts and icons are bundled; the page makes no request to
anything but the user's server and the map tile server configured on it.

## Checks

`tests/run.mjs` drives Chromium at 390 x 844 against `tests/mock-server.mjs` (which serves
`dist/` and a fake API that can refuse or swallow connections). The page is opened on
`localhost:4180` and told that the server is `127.0.0.1:4181`: two different sites, like
`https://localhost` and the real server on the phone, so the backend's
`Cross-Origin-Resource-Policy` header bites as it does there. The mock sends CORS headers
because a desktop browser needs them for `fetch`; the phone's native HTTP does not.

```sh
scripts/dx.sh npm run build
scripts/e2e.sh          # screenshots land in web/screenshots/ (git-ignored)
```

These checks do not run from a fresh clone yet. `playwright-core` is not a dependency of
`web/`: `scripts/e2e.sh` mounts a `node_modules` folder that has it, named by
`PLAYWRIGHT_MODULES`. The training status pages are fed from the file named by
`TRAINING_STATUS_FIXTURE`, the body of a training status answer. By default it is
`tests/fixtures/status.json`, an invented runner kept in the repository with the program that
writes it, `tests/fixtures/gen_status.py`, run by `scripts/fixture.sh`; set the variable to use
another file. The default of `PLAYWRIGHT_MODULES` in `scripts/e2e.sh` is a path on my machine:
set it to yours. The screenshots are not in the repository.

`tests/real.mjs` runs the same kind of flow against a real backend, reached through the
mock server in proxy mode (so the "server away" switch still works):

```sh
E2E_SCRIPT=tests/real.mjs BACKEND=http://<container>:8080 E2E_NETWORK=<docker network> \
  E2E_USER=<user> E2E_PASSWORD=<password> scripts/e2e.sh
```

Use a throwaway backend for this, never a live instance: the test signs in and out.
