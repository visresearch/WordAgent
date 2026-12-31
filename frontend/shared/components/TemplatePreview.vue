<template>
  <div class="viewer" :aria-label="$t('templates.preview')" :aria-busy="loading">
    <p v-if="loading">{{ $t('common.loading') }}</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <div v-else class="plain">{{ text }}</div>
  </div>
</template>

<script>
import { templateRequest, templateSnapshotText } from '../js/documentTemplates.mjs';

export default {
  props: { url: { type: String, required: true } },
  data: () => ({ loading: true, error: '', text: '' }),
  watch: {
    url: {
      immediate: true,
      async handler(url) {
        this.controller?.abort();
        const controller = this.controller = new AbortController();
        this.loading = true;
        this.error = '';
        try {
          const response = await templateRequest(url, { signal: controller.signal });
          const snapshot = await response.json();
          if (!controller.signal.aborted) this.text = templateSnapshotText(snapshot);
        } catch (err) {
          if (!controller.signal.aborted) this.error = this.$t('templates.loadFailed', { error: err.message });
        } finally {
          if (!controller.signal.aborted) this.loading = false;
        }
      }
    }
  },
  beforeUnmount() { this.controller?.abort(); }
};
</script>

<style scoped>
.viewer { overflow:auto; height:clamp(380px,66vh,900px); background:var(--ui-hover, #edf0f5); }
.viewer p { padding:10px; }
.plain { margin:12px; padding:22px; background:white; color:#181818; font:15px/1.7 sans-serif;
  white-space:pre-wrap; overflow-wrap:anywhere; }
</style>
