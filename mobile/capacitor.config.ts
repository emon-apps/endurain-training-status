import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'org.endurain.mobile',
  appName: 'Endurain',
  webDir: 'web/dist',
  server: {
    // origin of the bundled page is https://localhost
    androidScheme: 'https',
    // the server address is typed in by the user and may be plain http on a LAN
    cleartext: true,
  },
  android: {
    // <img> and ws:// to an http server, from the https://localhost page
    allowMixedContent: true,
    // only applies if the theme stops opting out of edge-to-edge (see README)
    adjustMarginsForEdgeToEdge: 'auto',
  },
  plugins: {
    // fetch/XHR go through native HTTP: no CORS, works with any self-hosted server
    CapacitorHttp: {
      enabled: true,
    },
    SplashScreen: {
      // the web code hides it once the first view is mounted
      launchAutoHide: false,
      // only used by the pre-Android 12 splash
      backgroundColor: '#1D9E75',
      androidScaleType: 'CENTER_INSIDE',
    },
  },
};

export default config;
