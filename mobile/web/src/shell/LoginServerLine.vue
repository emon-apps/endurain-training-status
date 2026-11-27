<script setup lang="ts">
import { useT } from '~/locales'

import { setServerUrl } from '~/offline/session'
import { currentServer, restartApp } from '~/setup/server'

const t = useT()
const server = currentServer()

async function change(): Promise<void> {
  await setServerUrl(null)
  restartApp()
}
</script>

<template>
  <p class="flex flex-wrap items-center justify-center gap-x-2 text-center text-hint">
    <span class="break-all">{{ t('mobile.login.server', { url: server }) }}</span>
    <button
      type="button"
      class="font-medium text-foreground underline underline-offset-2"
      data-testid="change-server"
      @click="change"
    >
      {{ t('mobile.login.change') }}
    </button>
  </p>
</template>
