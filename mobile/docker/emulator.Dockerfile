# Optional: an Android 15 emulator on top of the build image, to smoke-test an
# APK without a phone (see scripts/emulator-smoke.sh). Needs /dev/kvm.
ARG BUILD_IMAGE=endurain-android-build:1
FROM ${BUILD_IMAGE}
ARG SYSTEM_IMAGE="system-images;android-35;default;x86_64"
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpulse0 libnss3 libxkbfile1 libxcb-cursor0 libgl1 libxcomposite1 libxcursor1 \
        libxi6 libxtst6 libasound2 libdbus-1-3 libx11-xcb1 libxdamage1 \
    && rm -rf /var/lib/apt/lists/*
RUN /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=/opt/android-sdk "emulator" "${SYSTEM_IMAGE}"
ENV SYSTEM_IMAGE=${SYSTEM_IMAGE} \
    PATH=/opt/android-sdk/emulator:/opt/android-sdk/cmdline-tools/latest/bin:$PATH
