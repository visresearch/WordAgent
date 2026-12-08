<template>
  <div class="personalization-container">
    <!-- 自定义指令 -->
    <section class="setting-section">
      <div class="section-header">
        <UiIcon name="pencil-line" class="section-icon" />
        <div class="section-title-group">
          <h2 class="section-title">
            {{ $t('personalization.instructions') }}
          </h2>
          <p class="section-subtitle">
            {{ $t('personalization.instructionsDesc') }}
          </p>
        </div>
      </div>

      <div class="setting-item">
        <label class="setting-label">
          {{ $t('personalization.globalPrompt') }}
          <span class="label-hint">{{ $t('personalization.promptHint') }}</span>
        </label>
        <textarea
          v-model="localSettings.customPrompt"
          class="custom-prompt-input"
          :placeholder="$t('personalization.promptPlaceholder')"
          rows="6"
          @input="onSettingChange"
        ></textarea>
        <div class="input-footer">
          <span class="char-count">{{ $t('personalization.chars', { count: localSettings.customPrompt.length }) }}</span>
          <button v-if="localSettings.customPrompt.length > 0" class="btn-clear" @click="clearCustomPrompt">
            <UiIcon name="close" width="14" height="14" />
            {{ $t('common.clear') }}
          </button>
        </div>
      </div>

      <!-- 预设模板 -->
      <div class="setting-item">
        <label class="setting-label">{{ $t('personalization.quickTemplates') }}</label>
        <div class="template-grid">
          <button
            v-for="template in promptTemplates"
            :key="template.id"
            class="template-card"
            @click="applyTemplate(template)"
          >
            <div class="template-header">
              <UiIcon :name="template.icon" class="template-icon" />
              <span class="template-name">{{ template.name }}</span>
            </div>
            <p class="template-desc">
              {{ template.description }}
            </p>
          </button>
        </div>
      </div>
    </section>

    <LongTermMemorySetting
      :enabled="localSettings.enableLongTermMemory"
      :memory-api="memoryApi"
      @update:enabled="onMemoryEnabledChange"
    />
  </div>
</template>

<script>
import UiIcon from '../../../../shared/components/UiIcon.vue';
import { computed, ref, watch } from 'vue';
import api from '../js/api.js';
import { t } from '../../i18n/index.js';
import LongTermMemorySetting from '../../../../shared/components/setting/LongTermMemorySetting.vue';

export default {
  name: 'PersonalizationPane',
  components: { UiIcon, LongTermMemorySetting },
  props: {
    settings: {
      type: Object,
      required: true
    }
  },
  emits: ['update:settings'],
  setup(props, { emit }) {
    const localSettings = ref({
      customPrompt: props.settings.customPrompt ?? '',
      enableLongTermMemory: props.settings.enableLongTermMemory
    });

    watch(() => props.settings, (newVal) => {
      localSettings.value.customPrompt = newVal.customPrompt ?? '';
      localSettings.value.enableLongTermMemory = newVal.enableLongTermMemory;
    }, { deep: true });

    const promptTemplates = computed(() => [
      {
        id: 'academic',
        name: t('personalization.templates.academicName'),
        description: t('personalization.templates.academicDesc'),
        icon: 'book',
        prompt: t('personalization.templates.academicPrompt')
      },
      {
        id: 'creative',
        name: t('personalization.templates.creativeName'),
        description: t('personalization.templates.creativeDesc'),
        icon: 'pen',
        prompt: t('personalization.templates.creativePrompt')
      },
      {
        id: 'business',
        name: t('personalization.templates.businessName'),
        description: t('personalization.templates.businessDesc'),
        icon: 'business',
        prompt: t('personalization.templates.businessPrompt')
      },
      {
        id: 'casual',
        name: t('personalization.templates.casualName'),
        description: t('personalization.templates.casualDesc'),
        icon: 'chat',
        prompt: t('personalization.templates.casualPrompt')
      }
    ]);

    const emitChange = () => {
      emit('update:settings', {
        customPrompt: localSettings.value.customPrompt,
        enableLongTermMemory: localSettings.value.enableLongTermMemory
      });
    };

    const onSettingChange = () => {
      emitChange();
    };

    const onMemoryEnabledChange = (enabled) => {
      localSettings.value.enableLongTermMemory = enabled;
      emitChange();
    };

    const clearCustomPrompt = () => {
      localSettings.value.customPrompt = '';
      emitChange();
    };

    const applyTemplate = (template) => {
      localSettings.value.customPrompt = template.prompt;
      emitChange();
    };

    return {
      memoryApi: api,
      localSettings,
      promptTemplates,
      onSettingChange,
      onMemoryEnabledChange,
      clearCustomPrompt,
      applyTemplate
    };
  }
};
</script>

<style scoped src="../../../../shared/assets/setting.css"></style>

<style scoped>
.personalization-container {
  padding: 0;
}

.setting-item {
  margin-bottom: 24px;
}

.setting-item:last-child {
  margin-bottom: 0;
}

.setting-label {
  display: block;
  font-size: 14px;
  font-weight: 500;
  color: var(--ui-text, #333333);
  margin-bottom: 8px;
}

.label-hint {
  display: block;
  font-size: 12px;
  font-weight: 400;
  color: var(--ui-muted, #95a5a6);
  margin-top: 4px;
}

.custom-prompt-input {
  width: 100%;
  padding: 12px;
  border: 1px solid var(--ui-line, #dddddd);
  border-radius: 6px;
  font-size: 14px;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  line-height: 1.6;
  resize: vertical;
  transition: all 0.3s ease;
}

.custom-prompt-input:focus {
  outline: none;
  border-color: #667eea;
  box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
}

.custom-prompt-input::placeholder {
  color: var(--ui-muted, #bdc3c7);
}

.input-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 8px;
}

.char-count {
  font-size: 12px;
  color: var(--ui-muted, #95a5a6);
}

.btn-clear {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  background: transparent;
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  color: var(--ui-secondary, #7f8c8d);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-clear:hover {
  background: var(--ui-hover, #fee);
  border-color: #e74c3c;
  color: var(--ui-danger, #e74c3c);
}

.template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(200px, 100%), 1fr));
  gap: 12px;
  margin-top: 8px;
}

.template-card {
  padding: 16px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e8e8e8);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
  text-align: left;
}

.template-card:hover {
  background: var(--ui-canvas, #f8faff);
  border-color: #667eea;
}

.template-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.template-icon {
  width: 18px;
  height: 18px;
  color: var(--ui-accent, #667eea);
}

.template-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--ui-accent, #2c3e50);
}

.template-desc {
  font-size: 12px;
  color: var(--ui-secondary, #7f8c8d);
  margin: 0;
  line-height: 1.4;
}

</style>
