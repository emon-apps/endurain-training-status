<script setup lang="ts">
import { useT } from '~/locales'
import { ref } from 'vue'
import { Loader2, Server } from '@lucide/vue'

import AppLogo from '@/components/AppLogo.vue'
import LocaleSwitcher from '@/components/LocaleSwitcher.vue'
import ThemeToggle from '@/components/ThemeToggle.vue'

import { getLastServerUrl } from '~/offline/session'

import { checkServer, useServer } from './server'

const t = useT()

const address = ref(getLastServerUrl() ?? '')
const checking = ref(false)
const problem = ref<'invalid' | 'unreachable' | 'notEndurain' | null>(null)

async function submit(): Promise<void> {
  if (checking.value) return
  checking.value = true
  problem.value = null
  const result = await checkServer(address.value)
  if (result.ok) {
    await useServer(result.url)
    return
  }
  problem.value = result.reason
  checking.value = false
}
</script>

<template>
  <div
    class="flex min-h-svh flex-col bg-background px-4 pt-safe pb-safe text-foreground"
    data-testid="server-setup"
  >
    <div class="flex items-center justify-end gap-2 py-3">
      <LocaleSwitcher />
      <ThemeToggle />
    </div>
    <main class="mx-auto my-auto w-full max-w-md pb-16">
      <div class="mb-6 flex flex-col items-center gap-3 text-center">
        <AppLogo width="56" height="56" class="size-14" />
        <h1 class="text-page-title">{{ t('mobile.setup.title') }}</h1>
        <p class="text-body">{{ t('mobile.setup.intro') }}</p>
      </div>
      <form
        class="flex flex-col gap-3 rounded-card border border-border bg-card p-5"
        novalidate
        @submit.prevent="submit"
      >
        <label for="server-address" class="text-meta font-medium text-foreground">
          {{ t('mobile.setup.label') }}
        </label>
        <div class="relative">
          <Server
            class="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <input
            id="server-address"
            v-model="address"
            type="url"
            inputmode="url"
            autocapitalize="none"
            autocomplete="url"
            spellcheck="false"
            required
            class="h-12 w-full rounded-input border border-input bg-background ps-9 pe-3 text-base text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring/30"
            :placeholder="t('mobile.setup.placeholder')"
            :aria-invalid="problem !== null"
            aria-describedby="server-help"
          />
        </div>
        <p v-if="problem" class="text-field-error" role="alert" data-testid="server-error">
          {{ t(`mobile.setup.${problem}`) }}
        </p>
        <p id="server-help" class="text-hint">{{ t('mobile.setup.httpHint') }}</p>
        <button
          type="submit"
          class="mt-1 flex h-12 w-full items-center justify-center gap-2 rounded-input bg-primary font-medium text-primary-foreground disabled:opacity-60"
          :disabled="checking || !address.trim()"
        >
          <Loader2 v-if="checking" class="sync-spin size-4" />
          <span>{{ checking ? t('mobile.setup.checking') : t('mobile.setup.connect') }}</span>
        </button>
      </form>
    </main>
  </div>
</template>
