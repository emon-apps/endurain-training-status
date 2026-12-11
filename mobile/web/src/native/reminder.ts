import { Capacitor, ExceptionCode } from '@capacitor/core'
import { LocalNotifications, type LocalNotificationsPlugin } from '@capacitor/local-notifications'
import { Preferences } from '@capacitor/preferences'

import type { LooseT } from '~/locales'

type Driver = Pick<
  LocalNotificationsPlugin,
  'checkPermissions' | 'requestPermissions' | 'createChannel' | 'schedule' | 'cancel' | 'addListener'
>

declare global {
  interface Window {
    /** Stands in for the plugin in the browser checks. */
    __endurainNotifications?: Driver
  }
}

// the plugin's web version implements neither channels nor calendar schedules
const driver: Driver | null =
  window.__endurainNotifications ?? (Capacitor.isNativePlatform() ? LocalNotifications : null)

/** Whether this build can remind at all: the Android app, not a browser. */
export const reminderAvailable = driver !== null

const SETTING_KEY = 'endurain.reminder'
const REMINDER_ID = 1
const CHANNEL_ID = 'session-of-the-day'
// a drawable of the app's Android resources, looked up by name
const SMALL_ICON = 'ic_stat_reminder'
const DEFAULT_TIME = '08:00'

/** Kept on the phone, not on the account. */
export interface ReminderSetting {
  enabled: boolean
  /** "HH:MM", on the phone's clock. */
  time: string
}

export interface ReminderTexts {
  title: string
  body: string
  channel: string
}

/** What `<input type="time">` gives: "HH:MM", never the empty value its clear button leaves. */
export function isReminderTime(value: string): boolean {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(value)
}

// One operation at a time, in the order asked, so the last one asked wins for both the stored
// setting and what Android has scheduled: a switch-off or a sign-out made while Android asks for the
// permission runs after the switch-on, not under it. A failed operation does not stop the next ones.
let tail: Promise<unknown> = Promise.resolve()
function queued<T>(operation: () => Promise<T>): Promise<T> {
  const run = tail.then(operation)
  tail = run.catch(() => undefined)
  return run
}

export function reminderTexts(t: LooseT): ReminderTexts {
  return {
    title: t('nav.trainingStatus'),
    body: t('mobile.reminder.body'),
    channel: t('mobile.reminder.toggle'),
  }
}

export async function loadReminder(): Promise<ReminderSetting> {
  const { value } = await Preferences.get({ key: SETTING_KEY })
  try {
    return value ? (JSON.parse(value) as ReminderSetting) : { enabled: false, time: DEFAULT_TIME }
  } catch {
    return { enabled: false, time: DEFAULT_TIME }
  }
}

function saveReminder(setting: ReminderSetting): Promise<void> {
  return Preferences.set({ key: SETTING_KEY, value: JSON.stringify(setting) })
}

async function notificationsAllowed(): Promise<boolean> {
  return driver !== null && (await driver.checkPermissions()).display === 'granted'
}

async function createChannel(name: string): Promise<void> {
  try {
    // named in the language of the moment; Android renames a channel it already has
    await driver?.createChannel({ id: CHANNEL_ID, name, importance: 3 })
  } catch (error) {
    // Android 7 has no channels: the plugin refuses with this code and its notifications need none.
    // Not `instanceof CapacitorException`: the native bridge rejects with its own copy of the class.
    if ((error as { code?: unknown } | null)?.code !== ExceptionCode.Unavailable) throw error
  }
}

async function schedule(time: string, texts: ReminderTexts): Promise<void> {
  if (!driver) return
  await createChannel(texts.channel)
  await driver.schedule({
    notifications: [
      {
        id: REMINDER_ID,
        title: texts.title,
        body: texts.body,
        channelId: CHANNEL_ID,
        smallIcon: SMALL_ICON,
        // A calendar match, so every day at this hour on the phone's clock: `every: 'day'` counts from
        // now. Without `second` the plugin keeps the seconds of the moment it was called. No
        // `allowWhileIdle`: the reminder does not wake a phone in Doze.
        schedule: { on: { hour: Number(time.slice(0, 2)), minute: Number(time.slice(3, 5)), second: 0 } },
      },
    ],
  })
}

// stored once scheduled: a reminder Android refused is not kept on
async function turnOn(time: string, texts: ReminderTexts): Promise<void> {
  await schedule(time, texts)
  await saveReminder({ enabled: true, time })
}

async function turnOff(): Promise<void> {
  const { time } = await loadReminder()
  await saveReminder({ enabled: false, time })
  await driver?.cancel({ notifications: [{ id: REMINDER_ID }] })
}

/** Asks Android to let the app notify, then schedules. False when refused: nothing is stored nor scheduled. */
export function enableReminder(time: string, texts: ReminderTexts): Promise<boolean> {
  return queued(async () => {
    if (!driver || (await driver.requestPermissions()).display !== 'granted') return false
    await turnOn(time, texts)
    return true
  })
}

export function changeReminderTime(time: string, texts: ReminderTexts): Promise<void> {
  return queued(() => turnOn(time, texts))
}

export function disableReminder(): Promise<void> {
  return queued(turnOff)
}

/**
 * The setting as the panel shows it. A reminder whose permission Android took back since is turned
 * off, and `blocked` says so.
 */
export function readReminder(): Promise<{ setting: ReminderSetting; blocked: boolean }> {
  return queued(async () => {
    const setting = await loadReminder()
    if (!setting.enabled || (await notificationsAllowed())) return { setting, blocked: false }
    await turnOff()
    return { setting: { ...setting, enabled: false }, blocked: true }
  })
}

/**
 * Scheduled again at each start, so the language, an update of the app or a new time zone reach it.
 * Off, it unschedules: nothing Android kept from before stays.
 */
export function restoreReminder(texts: ReminderTexts): Promise<void> {
  return queued(async () => {
    const setting = await loadReminder()
    if (!setting.enabled) await driver?.cancel({ notifications: [{ id: REMINDER_ID }] })
    else if (await notificationsAllowed()) await schedule(setting.time, texts)
  })
}

/** Android holds the tap that started the app until a listener comes, so this may run before any screen. */
export async function onReminderTap(open: () => void): Promise<void> {
  await driver?.addListener('localNotificationActionPerformed', ({ notification }) => {
    if (notification.id === REMINDER_ID) open()
  })
}
