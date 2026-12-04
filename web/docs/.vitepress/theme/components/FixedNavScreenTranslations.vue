<script lang="ts" setup>
import { ref } from 'vue'
import VPLink from 'vitepress/dist/client/theme-default/components/VPLink.vue'
import { useFixedLangs } from '../composables/useFixedLangs'

const { locales, currentLang } = useFixedLangs()
const isOpen = ref(false)

function toggle() {
  isOpen.value = !isOpen.value
}
</script>

<template>
  <div
    v-if="locales.length > 1 && currentLang.label"
    class="VPNavScreenTranslations"
    :class="{ open: isOpen }"
  >
    <button class="title" type="button" @click="toggle">
      <span class="vpi-languages icon lang" />
      {{ currentLang.label }}
      <span class="vpi-chevron-down icon chevron" />
    </button>

    <ul class="list">
      <li v-for="locale in locales" :key="locale.key" class="item">
        <span
          v-if="locale.isActive"
          class="link active"
          aria-current="page"
          :lang="locale.lang"
          :dir="locale.dir"
        >
          {{ locale.text }} ✓
        </span>
        <VPLink
          v-else
          class="link"
          :href="locale.link"
          :lang="locale.lang"
          :hreflang="locale.lang"
          rel="alternate"
          :dir="locale.dir"
        >
          {{ locale.text }}
        </VPLink>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.VPNavScreenTranslations {
  height: 24px;
  overflow: hidden;
}

.VPNavScreenTranslations.open {
  height: auto;
}

.title {
  display: flex;
  align-items: center;
  font-size: 14px;
  font-weight: 500;
  color: var(--vp-c-text-1);
}

.icon {
  font-size: 16px;
}

.icon.lang {
  margin-right: 8px;
}

.icon.chevron {
  margin-left: 4px;
}

.list {
  padding: 4px 0 0 24px;
}

.link {
  display: inline-block;
  line-height: 32px;
  font-size: 13px;
  color: var(--vp-c-text-1);
}

.link.active {
  color: var(--vp-c-brand-1);
  font-weight: 600;
}
</style>
