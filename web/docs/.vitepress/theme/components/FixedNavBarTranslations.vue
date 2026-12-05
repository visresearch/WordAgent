<script lang="ts" setup>
import { useData } from 'vitepress'
import VPFlyout from 'vitepress/dist/client/theme-default/components/VPFlyout.vue'
import VPLink from 'vitepress/dist/client/theme-default/components/VPLink.vue'
import { useFixedLangs } from '../composables/useFixedLangs'

const { theme } = useData()
const { locales, currentLang } = useFixedLangs()
</script>

<template>
  <VPFlyout
    v-if="locales.length > 1 && currentLang.label"
    class="VPNavBarTranslations"
    icon="vpi-languages"
    :label="theme.langMenuLabel || 'Change language'"
  >
    <div class="items">
      <div
        v-for="locale in locales"
        :key="locale.key"
        class="VPMenuLink lang-item"
      >
        <span
          v-if="locale.isActive"
          class="link active"
          aria-current="page"
          :lang="locale.lang"
          :dir="locale.dir"
        >
          <span>{{ locale.text }}</span>
          <span class="check" aria-hidden="true">✓</span>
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
          <span>{{ locale.text }}</span>
        </VPLink>
      </div>
    </div>
  </VPFlyout>
</template>

<style scoped>
.VPNavBarTranslations {
  display: none;
}

@media (min-width: 1280px) {
  .VPNavBarTranslations {
    display: flex;
    align-items: center;
  }
}

.items {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-radius: 6px;
  padding: 0 12px;
  line-height: 32px;
  font-size: 14px;
  font-weight: 500;
  color: var(--vp-c-text-1);
  text-align: left;
  white-space: nowrap;
  transition:
    background-color 0.25s,
    color 0.25s;
}

a.link:hover {
  color: var(--vp-c-brand-1);
  background-color: var(--vp-c-default-soft);
}

.link.active {
  color: var(--vp-c-brand-1);
  font-weight: 600;
  background-color: var(--vp-c-default-soft);
  cursor: default;
}

.check {
  font-size: 12px;
  line-height: 1;
}
</style>
