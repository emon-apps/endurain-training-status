# Build image for the Endurain Android client: Node 22, JDK 21, Android SDK.
# Only free software goes in; the SDK licences are accepted non-interactively.
#
# Each of the three sources can be swapped for a local image, which is how
# the image is built on a machine without a usable network link:
#   docker build --build-arg JDK_IMAGE=... --build-arg SDK_IMAGE=... docker/
ARG NODE_IMAGE=node:22-bookworm
ARG JDK_IMAGE=eclipse-temurin:21-jdk
ARG SDK_IMAGE=sdk-download

FROM ${JDK_IMAGE} AS jdk

# Default SDK source: Google's command line tools, checked against a pinned hash.
FROM ${NODE_IMAGE} AS sdk-download
ARG CMDLINE_TOOLS_VERSION=11076708
ARG CMDLINE_TOOLS_SHA256=2d2d50857e4eb553af5a6dc3ad507a17adf43d115264b1afc116f95c92e5e258
ARG ANDROID_PLATFORM=android-35
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
RUN set -eux; \
    curl -fsSL -o /tmp/clt.zip "https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS_VERSION}_latest.zip"; \
    echo "${CMDLINE_TOOLS_SHA256}  /tmp/clt.zip" | sha256sum -c -; \
    mkdir -p /opt/android-sdk/cmdline-tools; \
    unzip -q /tmp/clt.zip -d /opt/android-sdk/cmdline-tools; \
    mv /opt/android-sdk/cmdline-tools/cmdline-tools /opt/android-sdk/cmdline-tools/latest; \
    rm /tmp/clt.zip; \
    yes | /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=/opt/android-sdk --licenses >/dev/null; \
    /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=/opt/android-sdk \
        "platform-tools" "platforms;${ANDROID_PLATFORM}" "build-tools;34.0.0" "build-tools;35.0.0"

FROM ${SDK_IMAGE} AS sdk

FROM ${NODE_IMAGE}
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
COPY --from=sdk /opt/android-sdk /opt/android-sdk
ENV JAVA_HOME=/opt/java/openjdk \
    ANDROID_HOME=/opt/android-sdk \
    ANDROID_SDK_ROOT=/opt/android-sdk \
    GRADLE_USER_HOME=/cache/gradle \
    npm_config_cache=/cache/npm \
    npm_config_update_notifier=false \
    HOME=/cache/home \
    LANG=C.UTF-8 \
    PATH=/opt/java/openjdk/bin:/opt/android-sdk/platform-tools:/opt/android-sdk/build-tools/35.0.0:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
# The build runs as the calling user, so the cache mount points are open to any uid.
RUN mkdir -p /cache/gradle /cache/npm /cache/home /work && chmod 1777 /cache/gradle /cache/npm /cache/home
WORKDIR /work
