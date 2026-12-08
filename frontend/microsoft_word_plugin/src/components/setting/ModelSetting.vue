<template>
  <div class="model-setting-container">
    <!-- 标题区 -->
    <div class="section-header">
      <UiIcon name="cube" class="section-icon" />
      <div class="section-title-group">
        <h2 class="section-title">
          {{ $t('model.title') }}
        </h2>
        <p class="section-subtitle">
          {{ $t('model.subtitle') }}
        </p>
      </div>
    </div>

    <!-- 工具栏 -->
    <div class="models-toolbar">
      <div class="toolbar-left">
        <span class="toolbar-title">{{ $t('model.configured') }}</span>
        <span v-if="enabledModelsCount > 0" class="models-count">{{ $t('model.availableCount', { count: enabledModelsCount }) }}</span>
      </div>
      <div class="toolbar-right">
        <button class="btn-add-provider" @click="addNewProvider">
          <UiIcon name="plus-small" width="14" height="14" />
          {{ $t('model.addProvider') }}
        </button>
      </div>
    </div>

    <!-- 提供商列表 -->
    <div class="providers-list">
      <!-- 提供商卡片 -->
      <template v-for="(provider, pIndex) in localProviders" :key="pIndex">
      <div class="provider-card">
        <!-- 提供商头部 -->
        <div class="provider-header">
          <div class="provider-info" @click="toggleProviderExpand(pIndex)">
            <UiIcon
              name="chevron-right"
              class="expand-icon"
              :class="{ expanded: provider.expanded }"
              width="12"
              height="12"
            />
            <span class="provider-name">{{ provider.name || $t('model.newProvider') }}</span>
            <span v-if="provider.models && provider.models.length" class="provider-meta">
              {{ $t('model.modelCount', { count: provider.models.length }) }}
            </span>
          </div>
          <div class="provider-actions">
            <button
              type="button"
              class="action-btn delete"
              :title="$t('common.delete')"
              :aria-label="$t('common.delete')"
              @click.stop="removeProvider(pIndex)"
            >
              <img :src="iconDelete" class="action-icon" alt="" />
            </button>
          </div>
        </div>

        <!-- 提供商配置表单（展开时显示） -->
        <div v-if="provider.expanded" class="provider-body">
          <!-- 配置字段 -->
          <div class="provider-form">
            <div class="form-row">
              <label class="field-label">{{ $t('model.name') }}</label>
              <input
                v-model="provider.name"
                type="text"
                class="field-input"
                :placeholder="$t('model.namePlaceholder')"
                @input="emitChange"
              />
            </div>
            <div class="form-row">
              <label class="field-label">API Key</label>
              <div class="api-key-wrapper">
                <input
                  v-model="provider.apiKey"
                  :type="provider.showKey ? 'text' : 'password'"
                  class="field-input"
                  placeholder="sk-..."
                  @input="emitChange"
                />
                <button class="btn-toggle-visibility" @click="provider.showKey = !provider.showKey">
                  <UiIcon name="eye" v-if="provider.showKey" width="16" height="16" />
                  <UiIcon name="eye-off" v-else width="16" height="16" />
                </button>
              </div>
            </div>
            <div class="form-row">
              <label class="field-label">Base URL</label>
              <input
                v-model="provider.baseUrl"
                type="text"
                class="field-input"
                placeholder="https://api.openai.com/v1"
                @input="emitChange"
              />
            </div>
            <div class="form-row">
              <label class="field-label">{{ $t('model.apiType') }}</label>
              <div class="api-type-segment">
                <button
                  type="button"
                  class="api-type-btn"
                  :class="{ active: provider.apiType === 'openai' }"
                  @click="setProviderApiType(pIndex, 'openai')"
                >
                  {{ $t('model.openaiCompatible') }} (Chat)
                </button>
                <button
                  type="button"
                  class="api-type-btn"
                  :class="{ active: provider.apiType === 'openai-responses' }"
                  @click="setProviderApiType(pIndex, 'openai-responses')"
                >
                  OpenAI Responses
                </button>
                <button
                  type="button"
                  class="api-type-btn"
                  :class="{ active: provider.apiType === 'anthropic' }"
                  @click="setProviderApiType(pIndex, 'anthropic')"
                >
                  Anthropic
                </button>
              </div>
            </div>
          </div>

          <!-- 模型操作按钮 -->
          <div class="model-actions-bar">
            <button class="btn-fetch" :disabled="provider.fetchingModels" @click="fetchModelsForProvider(pIndex)">
              <UiIcon name="refresh" width="14" height="14" />
              {{ provider.fetchingModels ? $t('model.fetching') : $t('model.fetch') }}
            </button>
            <button
              v-if="provider.availableModels && provider.availableModels.length > 0"
              class="btn-hide-available"
              @click="hideAvailableModels(pIndex)"
            >
              {{ $t('model.collapse') }}
            </button>
          </div>

          <!-- 可用模型列表（从API获取的，临时显示） -->
          <div v-if="provider.availableModels && provider.availableModels.length > 0" class="models-list available-models">
            <div class="models-list-header">
              <span>{{ $t('model.availableModels', { count: provider.availableModels.length }) }}</span>
              <span class="header-hint">{{ $t('model.addHint') }}</span>
            </div>
            <div class="models-list-body">
              <div
                v-for="model in provider.availableModels"
                :key="model.id"
                class="model-item"
                :class="{ 'is-added': isModelAdded(provider, model.id) }"
              >
                <div class="model-info">
                  <span class="model-name">{{ model.name || model.id }}</span>
                  <span class="model-id">{{ model.id }}</span>
                </div>
                <button
                  v-if="!isModelAdded(provider, model.id)"
                  class="btn-add-model"
                  :title="$t('model.addModel')"
                  @click="addModelFromAvailable(pIndex, model)"
                >
                  <UiIcon name="plus-small" width="12" height="12" />
                </button>
                <span v-else class="added-badge">{{ $t('model.added') }}</span>
              </div>
            </div>
          </div>

          <!-- 已添加的模型列表 -->
          <div v-if="provider.models && provider.models.length > 0" class="models-list added-models">
            <div class="models-list-header">
              <span>{{ $t('model.addedModels', { count: provider.models.length }) }}</span>
            </div>
            <div class="models-list-body">
              <div
                v-for="model in provider.models"
                :key="model.id"
                class="model-item"
              >
                <div class="model-info">
                  <span class="model-name">{{ model.name || model.id }}</span>
                  <span class="model-id">{{ model.id }}</span>
                </div>
                <div class="model-actions">
                  <label class="switch switch-sm">
                    <input v-model="model.enabled" type="checkbox" @change="emitChange" />
                    <span class="slider"></span>
                  </label>
                  <button
                    type="button"
                    class="btn-model-action"
                    :title="isTestingModel(pIndex, model.id) ? $t('common.testing') : $t('model.connect')"
                    :aria-label="isTestingModel(pIndex, model.id) ? $t('common.testing') : $t('model.connect')"
                    :aria-busy="isTestingModel(pIndex, model.id)"
                    :disabled="testingConnection !== null"
                    @click="testConnection(pIndex, model)"
                  >
                    <span v-if="isTestingModel(pIndex, model.id)" class="connection-spinner" aria-hidden="true"></span>
                    <img v-else :src="iconConnect" class="action-icon" alt="" />
                  </button>
                  <button
                    type="button"
                    class="btn-model-action"
                    :title="$t('settings.modelTitle')"
                    :aria-label="$t('settings.modelTitle')"
                    @click="openModelSettings(pIndex, model)"
                  >
                    <img :src="iconSetting" class="action-icon" alt="" />
                  </button>
                  <button
                    type="button"
                    class="btn-model-action btn-remove-model"
                    :title="$t('common.delete')"
                    :aria-label="$t('common.delete')"
                    @click="removeModelFromProvider(pIndex, model.id)"
                  >
                    <img :src="iconDelete" class="action-icon" alt="" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- 无模型提示 -->
          <div v-if="(!provider.models || provider.models.length === 0) && (!provider.availableModels || provider.availableModels.length === 0)" class="no-models-hint">
            <UiIcon name="disconnected" width="32" height="32" />
            <p>{{ $t('model.noModels') }}</p>
          </div>
        </div>
      </div>

      <div v-if="connectionFeedback && connectionFeedback.provider === provider" class="connection-feedback"
        :class="{ 'connection-feedback-error': connectionFeedback.error }"
        :role="connectionFeedback.error ? 'alert' : 'status'">
        <span>{{ connectionFeedback.message }}</span>
        <button type="button" :aria-label="$t('common.close')" @click="connectionFeedback = null">×</button>
      </div>
      </template>

      <!-- 空状态 -->
      <div v-if="localProviders.length === 0" class="empty-state">
        <UiIcon name="disconnected" width="64" height="64" />
        <p class="empty-text">
          {{ $t('model.empty') }}
        </p>
      </div>
    </div>
    <ModelParameterDialog
      v-if="editingModel"
      :model="editingModel"
      :provider-name="localProviders[editingTarget.providerIndex].name"
      @confirm="applyModelSettings"
      @close="editingTarget = null"
    />
  </div>
</template>

<script>
import UiIcon from '../../../../shared/components/UiIcon.vue';
import { ref, watch, computed, nextTick } from 'vue';
import api from '../js/api.js';
import { t } from '../../i18n/index.js';
import iconConnect from '../../../../shared/assets/icons/connect.svg';
import iconSetting from '../../../../shared/assets/icons/setting.svg';
import iconDelete from '../../../../shared/assets/icons/delete.svg';
import ModelParameterDialog from './ModelParameterDialog.vue';

export default {
  name: 'ModelSetting',
  components: { UiIcon, ModelParameterDialog },
  props: {
    providers: {
      type: Array,
      required: true
    }
  },
  emits: ['update:providers'],
  setup(props, { emit }) {
    const editingTarget = ref(null);
    const testingConnection = ref(null);
    const connectionFeedback = ref(null);
    const isSyncingFromLocal = ref(false);
    const isTestingModel = (providerIndex, modelId) => (
      testingConnection.value?.provider === localProviders.value[providerIndex]
      && testingConnection.value?.modelId === modelId
    );
    const localProviders = ref(props.providers.map(p => ({
      ...p,
      apiType: p.apiType || 'openai',
      enabled: p.enabled !== false,
      expanded: p.expanded || false,
      showKey: p.showKey || false,
      fetchingModels: p.fetchingModels || false
    })));

    watch(() => props.providers, (newVal) => {
      if (isSyncingFromLocal.value) return;
      // Replaced settings invalidate feedback and any in-flight result for the old form.
      connectionFeedback.value = null;
      localProviders.value = newVal.map(p => ({
        ...p,
        apiType: p.apiType || 'openai',
        enabled: p.enabled !== false,
        expanded: p.expanded || false,
        showKey: p.showKey || false,
        fetchingModels: p.fetchingModels || false
      }));
    }, { deep: true });

    const enabledModelsCount = computed(() => {
      let count = 0;
      localProviders.value.forEach(p => {
        if (p.enabled && p.models) {
          count += p.models.filter(m => m.enabled).length;
        }
      });
      return count;
    });

    const emitChange = () => {
      isSyncingFromLocal.value = true;
      emit('update:providers', localProviders.value.map(p => ({
        name: p.name,
        baseUrl: p.baseUrl,
        apiKey: p.apiKey,
        apiType: p.apiType || 'openai',
        models: p.models,
        enabled: p.enabled,
        expanded: p.expanded,
        showKey: p.showKey,
        fetchingModels: p.fetchingModels
      })));
      nextTick(() => { isSyncingFromLocal.value = false; });
    };

    const addNewProvider = () => {
      const newProvider = {
        name: '',
        baseUrl: '',
        apiKey: '',
        apiType: 'openai',
        models: [],
        enabled: true,
        expanded: true,
        showKey: false,
        fetchingModels: false
      };
      localProviders.value.push(newProvider);
      emitChange();
    };

    const editingModel = computed(() => {
      const target = editingTarget.value;
      return target
        ? localProviders.value[target.providerIndex]?.models?.find(model => model.id === target.modelId)
        : null;
    });
    const openModelSettings = (providerIndex, model) => {
      editingTarget.value = { providerIndex, modelId: model.id };
    };
    const applyModelSettings = (parameters) => {
      const target = editingTarget.value;
      const provider = target && localProviders.value[target.providerIndex];
      const modelIndex = provider?.models?.findIndex(model => model.id === target.modelId) ?? -1;
      if (modelIndex !== -1) {
        provider.models[modelIndex] = { ...provider.models[modelIndex], parameters: { ...parameters } };
        emitChange();
      }
      editingTarget.value = null;
    };

    const removeProvider = (index) => {
      const provider = localProviders.value[index];
      if (!provider) return;
      if (connectionFeedback.value?.provider === provider) connectionFeedback.value = null;
      if (editingTarget.value?.providerIndex === index) editingTarget.value = null;
      else if (editingTarget.value?.providerIndex > index) editingTarget.value.providerIndex--;
      localProviders.value.splice(index, 1);
      emitChange();
    };

    const toggleProviderExpand = (index) => {
      localProviders.value[index].expanded = !localProviders.value[index].expanded;
    };

    const fetchModelsForProvider = async (index) => {
      const provider = localProviders.value[index];

      if (!provider || provider.fetchingModels) return;
      connectionFeedback.value = null;
      if (!provider.apiKey?.trim() || !provider.baseUrl?.trim()) {
        connectionFeedback.value = { provider, error: true, message: t('model.credentialsRequired') };
        return;
      }

      provider.fetchingModels = true;

      try {
        const response = await api.fetchAvailableModels({
          baseUrl: provider.baseUrl.trim(),
          apiKey: provider.apiKey.trim(),
          apiType: provider.apiType || 'openai'
        });

        const availableModels = response.models ? response.models.map(m => ({
          id: m.id || m,
          name: m.name || m.id || m
        })) : [];

        if (!localProviders.value.includes(provider)) return;
        provider.availableModels = availableModels;
      } catch (error) {
        console.error('获取模型失败:', error);
        if (!localProviders.value.includes(provider)) return;
        connectionFeedback.value = { provider, error: true,
          message: t('model.fetchFailed', { error: error.message || t('model.checkConfig') }) };
      } finally {
        provider.fetchingModels = false;
      }
    };

    const testConnection = async (providerIndex, model) => {
      if (testingConnection.value !== null) return;
      connectionFeedback.value = null;
      const provider = localProviders.value[providerIndex];
      if (!provider?.apiKey?.trim() || !provider?.baseUrl?.trim()) {
        connectionFeedback.value = { provider, error: true, message: t('model.credentialsRequired') };
        return;
      }
      const modelName = model.name || model.id;
      testingConnection.value = { provider, modelId: model.id };
      try {
        const result = await api.testModelConnection({
          baseUrl: provider.baseUrl.trim(),
          apiKey: provider.apiKey.trim(),
          apiType: provider.apiType || 'openai',
          model: model.id
        });
        if (!localProviders.value.includes(provider)) return;
        connectionFeedback.value = {
          provider,
          error: false,
          message: t('model.connectionSuccess', { model: modelName, latency: result.latency_ms })
        };
      } catch (error) {
        if (!localProviders.value.includes(provider)) return;
        connectionFeedback.value = {
          provider,
          error: true,
          message: t('model.connectionFailed', { model: modelName, error: error.message || t('model.checkConfig') })
        };
      } finally {
        testingConnection.value = null;
      }
    };

    const isModelAdded = (provider, modelId) => {
      return provider.models && provider.models.some(m => m.id === modelId);
    };

    const addModelFromAvailable = (providerIndex, model) => {
      const provider = localProviders.value[providerIndex];
      if (!provider.models) {
        provider.models = [];
      }

      if (!isModelAdded(provider, model.id)) {
        provider.models.push({
          id: model.id,
          name: model.name || model.id,
          enabled: false
        });
        emitChange();
      }
    };

    const removeModelFromProvider = (providerIndex, modelId) => {
      const provider = localProviders.value[providerIndex];
      if (provider.models) {
        const idx = provider.models.findIndex(m => m.id === modelId);
        if (idx !== -1) {
          provider.models.splice(idx, 1);
          emitChange();
        }
      }
    };

    const hideAvailableModels = (index) => {
      localProviders.value[index].availableModels = [];
    };

    const setProviderApiType = (index, apiType) => {
      const provider = localProviders.value[index];
      if (!provider) {
        return;
      }
      if (provider.apiType !== apiType) {
        provider.apiType = apiType;
        emitChange();
      }
    };

    return {
      editingTarget,
      editingModel,
      openModelSettings,
      applyModelSettings,
      iconConnect,
      iconSetting,
      iconDelete,
      testingConnection,
      connectionFeedback,
      isTestingModel,
      testConnection,
      localProviders,
      enabledModelsCount,
      emitChange,
      addNewProvider,
      removeProvider,
      toggleProviderExpand,
      fetchModelsForProvider,
      isModelAdded,
      addModelFromAvailable,
      removeModelFromProvider,
      hideAvailableModels,
      setProviderApiType
    };
  }
};
</script>

<style scoped src="../../../../shared/assets/setting.css"></style>

<style scoped>
.model-setting-container {
  padding: 0;
}

/* 标题区 */
/* 工具栏 */
.models-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.toolbar-title {
  font-size: 14px;
  font-weight: 500;
  color: var(--ui-text, #333);
}

.models-count {
  font-size: 12px;
  color: var(--ui-accent, #667eea);
  background: var(--ui-canvas, #eff6ff);
  padding: 2px 8px;
  border-radius: 10px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.btn-add-provider {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: #667eea;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-add-provider:hover {
  background: #1d4ed8;
}

/* 提供商列表 */
.providers-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.provider-card {
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e8e8e8);
  border-radius: 10px;
  overflow: hidden;
}

.provider-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: var(--ui-canvas, #fafafa);
  border-bottom: 1px solid var(--ui-line, #f0f0f0);
}

.provider-info {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
}

.expand-icon {
  color: var(--ui-muted, #999);
  transition: transform 0.2s;
  flex-shrink: 0;
}

.expand-icon.expanded {
  transform: rotate(90deg);
}

.provider-name {
  font-size: 14px;
  font-weight: 500;
  color: var(--ui-text, #333);
}

.provider-meta {
  font-size: 12px;
  color: var(--ui-secondary, #888);
}

.provider-actions {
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

.connection-feedback { display: flex; align-items: flex-start; gap: 12px; padding: 12px; margin: 0; border: 1px solid var(--ui-line, #b7dfc6); border-radius: 8px; background: var(--ui-canvas, #effaf3); color: var(--ui-success, #24633b); font-size: 13px; overflow-wrap: anywhere; }
.connection-feedback span { flex: 1; min-width: 0; white-space: pre-wrap; }
.connection-feedback button { border: 0; background: transparent; color: inherit; font-size: 18px; cursor: pointer; }
.connection-feedback-error { border-color: var(--ui-control, #f0b6b6); background: var(--ui-canvas, #fff3f3); color: var(--ui-danger, #a12626); }

.action-icon {
  display: block;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

/* 提供商内容区 */
.provider-body {
  padding: 16px;
}

.provider-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 16px;
}

.form-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.form-row .field-label {
  width: 80px;
  flex-shrink: 0;
  font-size: 13px;
  color: var(--ui-secondary, #666);
  margin: 0;
}

.form-row .field-input {
  flex: 1;
  padding: 8px 12px;
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  font-size: 13px;
}

.form-row .field-input:focus {
  outline: none;
  border-color: #667eea;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.1);
}

.api-key-wrapper {
  display: flex;
  gap: 8px;
  flex: 1;
}

.api-key-wrapper .field-input {
  flex: 1;
}

/* Hide browser-native password reveal icons; keep only the custom eye button. */
.api-key-wrapper .field-input[type='password']::-ms-reveal,
.api-key-wrapper .field-input[type='password']::-ms-clear {
  display: none;
}

.api-key-wrapper .field-input[type='password']::-webkit-credentials-auto-fill-button,
.api-key-wrapper .field-input[type='password']::-webkit-contacts-auto-fill-button {
  visibility: hidden;
  display: none !important;
  pointer-events: none;
}

.btn-toggle-visibility {
  padding: 8px 10px;
  background: var(--ui-hover, #f5f5f5);
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  cursor: pointer;
  color: var(--ui-secondary, #666);
  transition: all 0.2s;
  display: flex;
  align-items: center;
}

.btn-toggle-visibility:hover {
  background: var(--ui-hover, #e8e8e8);
}

.api-type-segment {
  display: flex;
  flex: 1;
  gap: 8px;
  flex-wrap: wrap;
}

.api-type-btn {
  flex: 1;
  padding: 8px 12px;
  border: 1px solid var(--ui-line, #d9d9d9);
  border-radius: 6px;
  background: var(--ui-panel, #fff);
  color: var(--ui-text, #555);
  font-size: 13px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.api-type-btn:hover {
  border-color: #667eea;
  color: var(--ui-accent, #4f46e5);
  background: var(--ui-canvas, #f8faff);
}

.api-type-btn.active {
  border-color: #667eea;
  color: #fff;
  background: #667eea;
}

/* 模型操作按钮栏 */
.model-actions-bar {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--ui-line, #f0f0f0);
}

.btn-fetch {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  font-size: 13px;
  cursor: pointer;
  color: var(--ui-accent, #667eea);
  transition: all 0.2s;
}

.btn-fetch:hover:not(:disabled) {
  background: var(--ui-canvas, #f8faff);
  border-color: #667eea;
}

.btn-fetch:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-hide-available {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  font-size: 12px;
  color: var(--ui-secondary, #666);
  cursor: pointer;
  transition: all 0.2s;
}

.btn-hide-available:hover {
  background: var(--ui-hover, #f0f0f0);
}

/* 模型列表 */
.models-list {
  border: 1px solid var(--ui-line, #e8e8e8);
  border-radius: 8px;
  overflow: hidden;
  margin-bottom: 12px;
}

.models-list:last-child {
  margin-bottom: 0;
}

.models-list-header {
  padding: 10px 12px;
  background: var(--ui-canvas, #f8f8f8);
  border-bottom: 1px solid var(--ui-line, #e8e8e8);
  font-size: 12px;
  color: var(--ui-secondary, #666);
  font-weight: 500;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-hint {
  font-size: 11px;
  color: var(--ui-muted, #999);
  font-weight: normal;
}

.models-list-body {
  max-height: 240px;
  overflow-y: auto;
}

.model-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 12px;
  border-bottom: 1px solid var(--ui-line, #f0f0f0);
}

.model-item:last-child {
  border-bottom: none;
}

.model-item.is-added {
  background: var(--ui-canvas, #f9f9f9);
}

.model-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.model-name {
  font-size: 13px;
  color: var(--ui-text, #333);
}

.model-id {
  font-size: 11px;
  color: var(--ui-secondary, #888);
  font-family: 'Monaco', 'Menlo', 'Courier New', monospace;
}

.model-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  margin-left: 12px;
}

.btn-add-model {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  background: transparent;
  border: none;
  cursor: pointer;
  color: var(--ui-accent, #667eea);
  transition: all 0.2s;
}

.btn-add-model:hover {
  color: var(--ui-accent, #1d4ed8);
}

.added-badge {
  font-size: 11px;
  color: var(--ui-success, #10b981);
  background: var(--ui-success-bg, #d1fae5);
  padding: 2px 8px;
  border-radius: 10px;
}

.btn-model-action {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  color: var(--ui-muted, #999);
  transition: all 0.2s;
}

.btn-model-action:hover:not(:disabled) {
  background: var(--ui-hover, #f0f2ff);
}

.btn-model-action:disabled {
  cursor: wait;
  opacity: 0.55;
}

.connection-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid var(--ui-line, #dfe3fb);
  border-top-color: #667eea;
  border-radius: 50%;
  animation: connection-spin 0.8s linear infinite;
}

@keyframes connection-spin {
  to { transform: rotate(360deg); }
}

.btn-model-action:focus-visible,
.action-btn:focus-visible {
  outline: 2px solid #667eea;
  outline-offset: 2px;
}

.btn-remove-model:hover {
  background: var(--ui-hover, #fee2e2);
  color: var(--ui-danger, #dc2626);
}

/* 开关样式 */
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
  box-shadow: 0 1px 3px rgba(0,0,0,0.2);
}

.switch input:checked + .slider {
  background-color: #667eea;
}

.switch input:checked + .slider:before {
  transform: translateX(20px);
}

/* 小号开关 */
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

/* 无模型提示 */
.no-models-hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 32px 16px;
  color: var(--ui-muted, #bbb);
}

.no-models-hint svg {
  margin-bottom: 12px;
  opacity: 0.5;
}

.no-models-hint p {
  font-size: 13px;
  margin: 0;
}

/* 空状态 */
.empty-state {
  text-align: center;
  padding: 64px 24px;
  background: var(--ui-panel, white);
  color: var(--ui-muted, #bbb);
  border: 1px dashed var(--ui-line, #e0e0e0);
  border-radius: 12px;
}

.empty-state svg {
  opacity: 0.4;
  margin-bottom: 16px;
}

.empty-text {
  color: var(--ui-muted, #999);
  font-size: 14px;
  margin: 0;
}
</style>
