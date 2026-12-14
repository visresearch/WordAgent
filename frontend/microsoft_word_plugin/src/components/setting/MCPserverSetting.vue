<template>
  <div class="mcp-setting-container">
    <div class="section-header">
      <span
        class="section-icon section-icon-mask"
        :style="{ '--section-icon-url': `url(${iconMcp})` }"
        aria-hidden="true"
      ></span>
      <div class="section-title-group">
        <h2 class="section-title">
          {{ $t('mcp.title') }}
        </h2>
        <p class="section-subtitle">
          {{ $t('mcp.subtitle') }}
        </p>
      </div>
    </div>

    <div class="toolbar">
      <button class="btn-add-server" @click="addServer">
        <UiIcon name="plus-small" width="14" height="14" />
        {{ $t('mcp.addServer') }}
      </button>
    </div>

    <div v-if="localServers.length === 0" class="empty-state">
      <p>{{ $t('mcp.empty') }}</p>
    </div>

    <div class="server-list">
      <div
        v-for="(server, index) in localServers"
        :key="index"
        class="server-card"
      >
        <div class="server-header" @click="toggleExpand(index)">
          <div class="server-info">
            <UiIcon
              name="chevron-right"
              class="expand-icon"
              :class="{ expanded: server.expanded }"
              width="12"
              height="12"
            />
            <span class="server-name">{{ server.name || $t('mcp.unnamed') }}</span>
            <span v-if="server.builtin" class="builtin-badge">{{ $t('mcp.builtin') }}</span>
          </div>
          <div class="server-actions" @click.stop>
            <label class="switch switch-sm" :title="$t('mcp.toggle')">
              <input v-model="server.enabled" type="checkbox" @change="emitChange" />
              <span class="slider"></span>
            </label>
            <button v-if="!server.builtin" class="action-btn delete" :title="$t('common.delete')" @click.stop="removeServer(index)">
              <UiIcon name="trash" width="14" height="14" />
            </button>
          </div>
        </div>

        <div v-if="server.expanded" class="server-body">
          <p v-if="server.builtin" class="builtin-description">{{ $t('mcp.websearchDescription') }}</p>
          <div v-else class="form-row">
            <label class="field-label">{{ $t('mcp.serverName') }}</label>
            <input
              v-model="server.name"
              type="text"
              class="field-input"
              :placeholder="$t('mcp.namePlaceholder')"
              @input="emitChange"
            />
          </div>

          <div v-if="!server.builtin" class="form-row">
            <label class="field-label">{{ $t('mcp.config') }}</label>
            <div class="json-editor-wrapper">
              <div :ref="(el) => setLineNumberRef(index, el)" class="json-line-numbers">
                <span v-for="line in getLineCount(server.configSource)" :key="line">{{ line }}</span>
              </div>
              <textarea
                :ref="(el) => setTextareaRef(index, el)"
                v-model="server.configSource"
                class="json-editor"
                rows="10"
                spellcheck="false"
                :placeholder="$t('mcp.configPlaceholder')"
                @scroll="syncLineNumberScroll(index)"
                @input="onConfigChange(server, index)"
                @blur="onConfigBlur(server)"
              ></textarea>
            </div>
            <p v-if="server.jsonError" class="json-error">
              {{ server.jsonError }}
            </p>
          </div>

          <div class="action-row">
            <button
              class="btn-test"
              :disabled="server.testing"
              @click="testConnection(index)"
            >
              {{ server.testing ? $t('common.testing') : $t('mcp.testConnection') }}
            </button>
            <span
              v-if="server.testMessage"
              :class="['test-message', server.testSuccess ? 'success' : 'error']"
            >
              {{ server.testMessage }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import UiIcon from '../../../../shared/components/UiIcon.vue';
import { nextTick, ref, watch } from 'vue';
import api from '../js/api.js';
import iconMcp from '../../../../shared/assets/icons/mcp.svg';
import { t } from '../../i18n/index.js';

function normalizeServer(server = {}) {
  const name = server.name || '';
  const config = (server.config && typeof server.config === 'object') ? server.config : {};
  const configSource = typeof server.configSource === 'string'
    ? server.configSource
    : JSON.stringify(config, null, 2);

  return {
    name,
    config,
    builtin: config.builtin === 'open-websearch',
    enabled: server.enabled !== false,
    configSource,
    expanded: server.expanded ?? false,
    testing: false,
    testSuccess: false,
    testMessage: '',
    jsonError: ''
  };
}

export default {
  components: { UiIcon },
  name: 'MCPserverSetting',
  props: {
    mcpServers: {
      type: Array,
      required: true
    }
  },
  emits: ['update:mcp-servers'],
  setup(props, { emit }) {
    const localServers = ref((props.mcpServers || []).map(normalizeServer));
    const isSyncingFromLocal = ref(false);
    const textareaRefs = {};
    const lineNumberRefs = {};

    watch(() => props.mcpServers, (newVal) => {
      if (isSyncingFromLocal.value) {
        return;
      }
      localServers.value = (newVal || []).map(normalizeServer);
    }, { deep: true });

    const emitChange = () => {
      isSyncingFromLocal.value = true;
      emit('update:mcp-servers', localServers.value.map((s) => ({
        name: s.name,
        config: s.config,
        configSource: s.configSource,
        enabled: s.enabled !== false,
        expanded: s.expanded
      })));
      nextTick(() => {
        isSyncingFromLocal.value = false;
      });
    };

    const getLineCount = (source) => {
      return Math.max(1, (source || '').split('\n').length);
    };

    const setTextareaRef = (index, el) => {
      if (el) {
        textareaRefs[index] = el;
      } else {
        delete textareaRefs[index];
      }
    };

    const setLineNumberRef = (index, el) => {
      if (el) {
        lineNumberRefs[index] = el;
      } else {
        delete lineNumberRefs[index];
      }
    };

    const syncLineNumberScroll = (index) => {
      const textarea = textareaRefs[index];
      const linePanel = lineNumberRefs[index];
      if (textarea && linePanel) {
        linePanel.scrollTop = textarea.scrollTop;
      }
    };

    const parseConfig = (server) => {
      try {
        const source = (server.configSource || '').trim();
        if (!source) {
          server.config = {};
          server.jsonError = '';
          return false;
        }

        const parsed = JSON.parse(server.configSource || '{}');
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          server.jsonError = t('mcp.objectRequired');
          return false;
        }

        // 兼容用户直接粘贴 { mcpServers: { name: config } } 的完整配置格式
        if (parsed.mcpServers && typeof parsed.mcpServers === 'object' && !Array.isArray(parsed.mcpServers)) {
          const entries = Object.entries(parsed.mcpServers);
          if (!entries.length) {
            server.jsonError = t('mcp.serversEmpty');
            return false;
          }

          const targetName = server.name && parsed.mcpServers[server.name]
            ? server.name
            : entries[0][0];
          const targetConfig = parsed.mcpServers[targetName];

          if (!targetConfig || typeof targetConfig !== 'object' || Array.isArray(targetConfig)) {
            server.jsonError = t('mcp.serverObjectRequired');
            return false;
          }

          server.name = targetName;
          server.config = targetConfig;
          server.jsonError = '';
          return true;
        }

        server.config = parsed;
        server.jsonError = '';
        return true;
      } catch (error) {
        server.jsonError = t('mcp.jsonError', { error: error.message });
        return false;
      }
    };

    const onConfigChange = (server, index) => {
      parseConfig(server);
      syncLineNumberScroll(index);
      emitChange();
    };

    const onConfigBlur = (server) => {
      parseConfig(server);
      emitChange();
    };

    const addServer = () => {
      localServers.value.push({
        name: '',
        config: {},
        enabled: true,
        configSource: '',
        expanded: true,
        testing: false,
        testSuccess: false,
        testMessage: '',
        jsonError: ''
      });
      emitChange();
    };

    const removeServer = (index) => {
      if (localServers.value[index]?.builtin) return;
      localServers.value.splice(index, 1);
      emitChange();
    };

    const toggleExpand = (index) => {
      localServers.value[index].expanded = !localServers.value[index].expanded;
      emitChange();
    };

    const testConnection = async (index) => {
      const server = localServers.value[index];
      if (!server || server.testing) return;
      if (!server.name.trim()) {
        server.testSuccess = false;
        server.testMessage = t('mcp.nameRequired');
        return;
      }

      if (!(server.configSource || '').trim()) {
        server.testSuccess = false;
        server.testMessage = t('mcp.configRequired');
        return;
      }

      if (!parseConfig(server)) {
        server.testSuccess = false;
        server.testMessage = t('mcp.fixJson');
        return;
      }

      server.testing = true;
      server.testMessage = '';

      try {
        const result = await api.testMcpServer({
          name: server.name,
          config: server.config
        });
        server.testSuccess = !!result.success;
        server.testMessage = result.success ? t('mcp.success') : (result.message || t('mcp.failed'));
      } catch (error) {
        server.testSuccess = false;
        server.testMessage = error.message || t('mcp.failed');
      } finally {
        server.testing = false;
      }
    };

    return {
      iconMcp,
      localServers,
      addServer,
      removeServer,
      toggleExpand,
      onConfigChange,
      onConfigBlur,
      getLineCount,
      setTextareaRef,
      setLineNumberRef,
      syncLineNumberScroll,
      testConnection,
      emitChange
    };
  }
};
</script>

<style scoped src="../../../../shared/assets/setting.css"></style>

<style scoped>
.mcp-setting-container {
  width: 100%;
}

.toolbar {
  margin-bottom: 16px;
}

.btn-add-server {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: none;
  border-radius: 8px;
  background: #10b981;
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  padding: 8px 12px;
  cursor: pointer;
}

.btn-add-server:hover {
  background: #059669;
}

.empty-state {
  border: 1px dashed var(--ui-line, #d1d5db);
  border-radius: 10px;
  padding: 20px;
  color: var(--ui-secondary, #6b7280);
  font-size: 13px;
  text-align: center;
}

.server-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.server-card {
  border: 1px solid var(--ui-line, #e5e7eb);
  border-radius: 10px;
  overflow: hidden;
  background: var(--ui-panel, #ffffff);
}

.server-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  background: var(--ui-canvas, #f9fafb);
  cursor: pointer;
}

.server-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.expand-icon {
  color: var(--ui-secondary, #6b7280);
  transition: transform 0.2s ease;
}

.expand-icon.expanded {
  transform: rotate(90deg);
}

.server-name {
  font-size: 14px;
  font-weight: 500;
  color: var(--ui-text, #111827);
}

.builtin-badge {
  font-size: 12px;
  color: var(--ui-secondary, #6b7280);
}

.builtin-description {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--ui-secondary, #6b7280);
}

.server-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  cursor: pointer;
  color: var(--ui-secondary, #666);
  transition: all 0.2s;
}

.action-btn:hover {
  background: var(--ui-hover, #f5f5f5);
  color: var(--ui-text, #333);
}

.action-btn.delete:hover {
  background: var(--ui-hover, #fee2e2);
  color: var(--ui-danger, #dc2626);
  border-color: var(--ui-line, #fecaca);
}

.server-body {
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ui-text, #374151);
}

.field-input {
  border: 1px solid var(--ui-line, #d1d5db);
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
  color: var(--ui-text, #111827);
  outline: none;
}

.field-input:focus {
  border-color: #667eea;
  box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.15);
}

.json-editor {
  width: 100%;
  border: none;
  border-left: 1px solid #1f2937;
  border-radius: 0;
  padding: 12px;
  box-sizing: border-box;
  background: transparent;
  color: #e5e7eb;
  font-size: 12px;
  line-height: 1.5;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  outline: none;
  resize: vertical;
  min-height: 220px;
}

.json-editor-wrapper {
  display: flex;
  border: 1px solid #111827;
  border-radius: 8px;
  background: #0b0f17;
  overflow: hidden;
}

.json-editor-wrapper:focus-within {
  border-color: #667eea;
  box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.2);
}

.json-line-numbers {
  width: 42px;
  padding: 12px 8px;
  box-sizing: border-box;
  background: #0f1520;
  color: var(--ui-secondary, #6b7280);
  font-size: 12px;
  line-height: 1.5;
  text-align: right;
  user-select: none;
  overflow: hidden;
}

.json-line-numbers span {
  display: block;
}

.json-error {
  margin: 0;
  color: var(--ui-danger, #dc2626);
  font-size: 12px;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.btn-test {
  border: none;
  border-radius: 8px;
  padding: 8px 14px;
  background: #4f46e5;
  color: #ffffff;
  font-size: 13px;
  cursor: pointer;
}

.btn-test:hover:not(:disabled) {
  background: #4338ca;
}

.btn-test:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.test-message {
  font-size: 12px;
}

.test-message.success {
  color: var(--ui-success, #059669);
}

.test-message.error {
  color: var(--ui-danger, #dc2626);
}

.switch {
  position: relative;
  display: inline-block;
  width: 44px;
  height: 24px;
}

.switch input {
  opacity: 0;
  width: 0;
  height: 0;
}

.slider {
  position: absolute;
  cursor: pointer;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: var(--ui-control, #ccc);
  transition: 0.3s;
  border-radius: 24px;
}

.slider:before {
  position: absolute;
  content: "";
  height: 18px;
  width: 18px;
  left: 3px;
  bottom: 3px;
  background-color: white;
  transition: 0.3s;
  border-radius: 50%;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
}

.switch input:checked + .slider {
  background-color: #667eea;
}

.switch input:checked + .slider:before {
  transform: translateX(20px);
}

.switch-sm {
  width: 36px;
  height: 20px;
}

.switch-sm .slider:before {
  height: 14px;
  width: 14px;
  left: 3px;
  bottom: 3px;
}

.switch-sm input:checked + .slider:before {
  transform: translateX(16px);
}
</style>
