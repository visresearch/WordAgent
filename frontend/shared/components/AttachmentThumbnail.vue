<template>
  <img v-if="src" :key="src" :src="src" alt="" class="attachment-thumbnail"
    :loading="baseUrl ? 'lazy' : 'eager'" @error="src = ''" />
  <slot v-else />
</template>

<script setup>
import { ref, watch } from 'vue';
import { isImageAttachment } from '../js/chatAttachments.mjs';

const props = defineProps({
  file: { type: Object, required: true },
  baseUrl: { type: String, default: '' }
});
const src = ref('');

watch(() => [props.file, props.baseUrl], ([file, baseUrl], _, onCleanup) => {
  src.value = '';
  if (!isImageAttachment(file)) return;
  if (file instanceof Blob) {
    const url = URL.createObjectURL(file);
    src.value = url;
    onCleanup(() => URL.revokeObjectURL(url));
  } else {
    const path = file.project_path || (file.file_id && `uploads/${file.file_id}`);
    if (path && baseUrl) src.value = `${baseUrl}/api/chat/file?path=${encodeURIComponent(path)}`;
  }
}, { immediate: true });
</script>

<style scoped>
.attachment-thumbnail {
  display: block;
  flex: 0 0 auto;
  width: 36px;
  height: 36px;
  object-fit: contain;
  border: 1px solid var(--ui-line, #d8d8d8);
  border-radius: 4px;
  background: var(--ui-canvas, #fff);
}
</style>
