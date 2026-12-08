<template>
  <div class="plugin-setting-container">
    <div class="section-header">
      <span
        class="section-icon section-icon-mask"
        :style="{ '--section-icon-url': `url(${iconPlugin})` }"
        aria-hidden="true"
      ></span>
      <div class="section-title-group">
        <h2 class="section-title">{{ $t('plugin.managementTitle') }}</h2>
        <p class="section-subtitle">{{ $t('plugin.subtitle') }}</p>
      </div>
    </div>

    <div class="plugin-panel">
      <div v-if="message" :class="['plugin-message', messageError ? 'error' : 'success']">
        {{ message }}
      </div>

      <div v-if="loading" class="plugin-muted">
        {{ $t('plugin.loading') }}
      </div>
      <div v-for="plugin in plugins" :key="plugin.id" class="plugin-card">
        <div class="plugin-info">
          <strong>{{ plugin.name }}</strong>
          <p>{{ plugin.id === 'ocr' ? $t('plugin.ocrDescription') : plugin.description }}</p>
          <small>{{ plugin.package || plugin.source || plugin.id }}</small>
        </div>
        <button
          v-if="plugin.installed"
          class="plugin-button danger"
          :disabled="busy.includes(plugin.id)"
          @click="remove(plugin)"
        >
          {{ busy.includes(plugin.id) ? $t('plugin.removing') : $t('plugin.remove') }}
        </button>
        <button
          v-else
          class="plugin-button"
          :disabled="busy.includes(plugin.id)"
          @click="install(plugin.id)"
        >
          {{ busy.includes(plugin.id) ? $t('plugin.installing') : $t('plugin.install') }}
        </button>
      </div>

      <div class="plugin-custom">
        <h3>{{ $t('plugin.customTitle') }}</h3>
        <p>{{ $t('plugin.customHint') }}</p>
        <div class="plugin-form">
          <input
            v-model.trim="customSource"
            type="url"
            :disabled="customBusy"
            :placeholder="$t('plugin.githubPlaceholder')"
            @keyup.enter="installCustom"
          />
          <button class="plugin-button" :disabled="!customSource || customBusy" @click="installCustom">
            {{ customBusy ? $t('plugin.installing') : $t('plugin.installCustom') }}
          </button>
        </div>
      </div>

      <div v-if="selectedOperation" class="plugin-log">
        <strong>{{ $t('plugin.log') }} · {{ selectedOperation.pluginId }}</strong>
        <pre>{{ selectedOperation.logs.join('\n') }}</pre>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import api from '../js/api.js';
import iconPlugin from '../../../../shared/assets/icons/plugin.svg';
import { t } from '../../i18n/index.js';

const plugins = ref([]);
const busy = ref([]);
const operations = ref({});
const selectedId = ref('');
const customSource = ref('');
const customBusy = ref(false);
const customOperationId = ref('');
const loading = ref(true);
const message = ref('');
const messageError = ref(false);
const selectedOperation = computed(() => operations.value[selectedId.value]);
let timer;
let polling = false;

async function refresh() {
  try {
    const data = await api.getPlugins();
    plugins.value = data.plugins || [];
    busy.value = data.busy || [];
    for (const operation of data.operations || []) {
      operations.value[operation.id] = operation;
      if (!selectedId.value) {
        selectedId.value = operation.id;
      }
    }
  } catch (error) {
    message.value = error.message;
    messageError.value = true;
  } finally {
    loading.value = false;
  }
}

async function poll() {
  if (polling) {
    return;
  }
  polling = true;
  try {
    const active = Object.values(operations.value).filter(item => item.status === 'running');
    for (const operation of active) {
      const next = await api.getPluginOperation(operation.id);
      operations.value[operation.id] = next;
      if (next.status !== 'running') {
        if (next.id === selectedId.value) {
          messageError.value = next.status === 'failed';
          message.value = messageError.value ? next.error : t(next.action === 'install' ? 'plugin.installDone' : 'plugin.removeDone');
        }
        if (next.id === customOperationId.value) {
          customBusy.value = false;
          customOperationId.value = '';
          if (next.status === 'completed') {
            customSource.value = '';
          }
        }
        await refresh();
      }
    }
  } catch (error) {
    message.value = error.message;
    messageError.value = true;
  } finally {
    polling = false;
  }
}

function track(operation, action = 'install') {
  operations.value[operation.operationId] = {
    id: operation.operationId,
    pluginId: operation.pluginId,
    action,
    status: 'running',
    logs: []
  };
  selectedId.value = operation.operationId;
  busy.value = [...new Set([...busy.value, operation.pluginId])];
  message.value = '';
}

async function install(source) {
  if (busy.value.includes(source)) return;
  busy.value = [...busy.value, source];
  message.value = '';
  messageError.value = false;
  try {
    track(await api.installPlugin(source));
  } catch (error) {
    busy.value = busy.value.filter(id => id !== source);
    message.value = error.message;
    messageError.value = true;
  }
}

async function installCustom() {
  if (!customSource.value || customBusy.value) {
    return;
  }
  try {
    let url;
    try {
      url = new URL(customSource.value);
    } catch {
      throw new Error(t('plugin.invalidGitHub'));
    }
    if (url.protocol !== 'https:' || url.host.toLowerCase() !== 'github.com' || url.pathname.split('/').filter(Boolean).length < 2) {
      throw new Error(t('plugin.invalidGitHub'));
    }
    customBusy.value = true;
    const operation = await api.installPlugin(customSource.value);
    customOperationId.value = operation.operationId;
    track(operation);
  } catch (error) {
    customBusy.value = false;
    message.value = error.message;
    messageError.value = true;
  }
}

async function remove(plugin) {
  if (busy.value.includes(plugin.id)) return;
  // Lock immediately, including the time before the server returns an operation ID.
  busy.value = [...busy.value, plugin.id];
  message.value = '';
  messageError.value = false;
  try {
    const operation = await api.removePlugin(plugin.id);
    track(operation, 'remove');
  } catch (error) {
    busy.value = busy.value.filter(id => id !== plugin.id);
    message.value = error.message;
    messageError.value = true;
  }
}

onMounted(async () => {
  await refresh();
  timer = setInterval(poll, 800);
});
onUnmounted(() => clearInterval(timer));
</script>

<style scoped src="../../../../shared/assets/setting.css"></style>

<style scoped>
.plugin-panel { display: flex; flex-direction: column; gap: 14px; }
.plugin-card, .plugin-custom { display: flex; align-items: center; gap: 16px; padding: 16px; border: 1px solid var(--ui-line, #e5e7eb); border-radius: 10px; background: var(--ui-panel, #fff); }
.plugin-info { flex: 1; min-width: 0; }
.plugin-info p, .plugin-custom p { margin: 5px 0; color: var(--ui-secondary, #737b86); font-size: 13px; line-height: 1.5; }
.plugin-info small { color: var(--ui-muted, #949ca6); }
.plugin-button { border: 0; border-radius: 7px; background: #4f67c6; color: white; padding: 8px 14px; cursor: pointer; white-space: nowrap; }
.plugin-button.danger { background: #dc2626; }
.plugin-button:disabled { background: var(--ui-control, #cbd0d8); cursor: not-allowed; }
.plugin-custom { display: block; }
.plugin-custom h3 { font-size: 15px; margin: 0; }
.plugin-form { display: flex; gap: 8px; margin-top: 12px; }
.plugin-form input { flex: 1; min-width: 0; padding: 8px 10px; border: 1px solid var(--ui-line, #d4d9e1); border-radius: 7px; }
.plugin-message { padding: 9px 12px; border-radius: 7px; color: var(--ui-success, #166534); background: var(--ui-canvas, #ecfdf3); }
.plugin-message.error { color: var(--ui-danger, #b91c1c); background: var(--ui-hover, #fef2f2); }
.plugin-muted { color: var(--ui-secondary, #737b86); }
.plugin-log { margin-top: 4px; }
.plugin-log pre { max-height: 260px; overflow: auto; padding: 12px; border-radius: 7px; color: #d1d5db; background: #1f2937; font-size: 11px; white-space: pre-wrap; }
</style>
