# What the web layer needs from the Android shell

Nothing beyond the plugin list, but these settings matter:

1. **Cleartext HTTP.** The user's server may be `http://` on a LAN/VPN address.
   - `capacitor.config`: `server.androidScheme: 'https'` (origin `https://localhost`), `server.cleartext: true`.
   - `AndroidManifest.xml`: `android:usesCleartextTraffic="true"` on `<application>`.
2. **Mixed content.** The realtime channel is `ws://server/api/v1/ws`. From `https://localhost` it is
   blocked unless `android.allowMixedContent: true` is set in `capacitor.config`. Avatars and activity
   photos do not need it: the web code fetches them through native HTTP and shows blob URLs.
3. **CapacitorHttp enabled** (`plugins.CapacitorHttp.enabled: true`). The web code calls
   plain `fetch`; without the native patch a cross-origin server would need CORS for `https://localhost`.
4. **Status bar / safe areas.** The page uses `viewport-fit=cover` and `env(safe-area-inset-*)`.
   Either leave the webview below the status bar (`StatusBar.setOverlaysWebView({ overlay: false })`,
   which the web code requests at start) or make sure the insets are reported (Android 15 edge-to-edge:
   `android.adjustMarginsForEdgeToEdge: 'auto'` in `capacitor.config`).
5. **Splash screen.** `SplashScreen.launchAutoHide: false` is fine: the web code calls
   `SplashScreen.hide()` once the first view is mounted (and after 4 s at worst).
6. **Back button.** Handled in the web code through `@capacitor/app` (`backButton` listener); no native code needed.
7. **Routing.** The app uses hash routes (`index.html#/activity/12`), so no server-side fallback is required.
8. **Reminder icon.** The daily reminder names its small icon `ic_stat_reminder`, looked up by name in
   `res/drawable`: the drawable has to stay there.

Not used for now: `@capacitor/filesystem`, `@capacitor/browser`, `@capacitor/haptics` (may stay installed).
