#!/usr/bin/env bash
# Boots a headless Android 15 emulator in Docker, installs the APK, starts the
# app and saves screenshots plus the app's log lines. Needs /dev/kvm.
#
#   scripts/emulator-smoke.sh dist/endurain-0.1.0.apk [output-dir]
set -euo pipefail

APK=$(realpath "${1:?usage: emulator-smoke.sh <apk> [output-dir]}")
OUT=$(realpath -m "${2:-emulator-out}")
IMAGE=${ENDURAIN_EMULATOR_IMAGE:-endurain-android-emulator:1}
ROOT=$(cd "$(dirname "$0")/.." && pwd)

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" -f "$ROOT/docker/emulator.Dockerfile" "$ROOT/docker"
fi
mkdir -p "$OUT"

docker run --rm --device /dev/kvm --memory 5g --cpus 3 \
  -v "$APK":/app.apk:ro -v "$OUT":/out -e OUT_UID="$(id -u):$(id -g)" \
  "$IMAGE" bash -c '
    set -e
    export ANDROID_AVD_HOME=/tmp/avd
    mkdir -p "$ANDROID_AVD_HOME"
    echo no | avdmanager create avd -n smoke -k "$SYSTEM_IMAGE" -d pixel_6 --force >/dev/null
    emulator -avd smoke -no-window -no-audio -no-boot-anim -no-snapshot -no-metrics \
      -gpu swiftshader_indirect -memory 2048 -cores 2 >/out/emulator.log 2>&1 &
    timeout 120 adb wait-for-device || { echo "emulator did not start"; tail -n 20 /out/emulator.log; exit 1; }
    for i in $(seq 1 180); do
      [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d "\r")" = 1 ] && break
      sleep 2
    done
    [ "$(adb shell getprop sys.boot_completed | tr -d "\r")" = 1 ] || { echo "emulator did not boot"; exit 1; }
    echo "booted: Android $(adb shell getprop ro.build.version.release | tr -d "\r"), WebView $(adb shell dumpsys webviewupdate | sed -n "s/.*Current WebView package (name, version): (\(.*\))/\1/p")"
    adb install -r /app.apk
    adb logcat -c
    adb shell am start -W -n org.endurain.mobile/.MainActivity
    sleep 4;  adb exec-out screencap -p > /out/01-launch.png
    sleep 16; adb exec-out screencap -p > /out/02-first-screen.png
    adb shell settings put system user_rotation 1 || true
    adb shell settings put system accelerometer_rotation 0 || true
    sleep 4;  adb exec-out screencap -p > /out/03-landscape.png
    adb logcat -d -v brief | grep -E "Capacitor|chromium|AndroidRuntime|org.endurain" > /out/logcat.txt || true
    adb shell dumpsys package org.endurain.mobile | grep -E "versionName|versionCode|targetSdk|granted=true" > /out/package.txt || true
    adb emu kill >/dev/null 2>&1 || true
    chown -R "$OUT_UID" /out
  '
ls -l "$OUT"
