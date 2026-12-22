<template>
  <div class="general-setting-container">
    <section class="setting-section">
      <!-- 标题区 -->
      <div class="section-header">
        <span class="section-icon section-icon-mask general-setting-icon" aria-hidden="true"></span>
        <div class="section-title-group">
          <h2 class="section-title">
            {{ $t('general.title') }}
          </h2>
          <p class="section-subtitle">
            {{ $t('general.subtitle') }}
          </p>
        </div>
      </div>

      <div class="setting-row">
        <label for="language" class="setting-label">{{ $t('general.language') }}</label>
        <SettingDropdown id="language" :model-value="localSettings.language" :options="languageOptions"
          @update:model-value="selectLanguage" />
      </div>

      <div class="setting-row appearance-row">
        <span id="appearance-label" class="setting-label">{{ $t('general.appearance') }}</span>
        <div class="appearance-picker" role="radiogroup" aria-labelledby="appearance-label">
          <label v-for="option in appearanceOptions" :key="option.mode" class="appearance-option">
            <input type="radio" name="addin-appearance" :value="option.mode"
              :checked="appearanceMode === option.mode" @change="setAppearanceMode(option.mode)" />
            <span><img :src="option.icon" alt="" />{{ $t('general.appearanceModes.' + option.mode, { host: hostName }) }}</span>
          </label>
        </div>
      </div>

      <div class="setting-row">
        <label for="initial-chat-zoom" class="setting-label">{{ $t('general.initialChatZoom') }}</label>
        <SettingDropdown id="initial-chat-zoom" :model-value="initialChatZoom" :options="chatZoomOptions"
          @update:model-value="setInitialChatZoom" />
      </div>

      <!-- 启动时显示AI面板 -->
      <div class="setting-row">
        <span class="setting-label">{{ $t('general.showPanel') }}</span>
        <label class="switch">
          <input v-model="localSettings.showPanelOnStart" type="checkbox" @change="emitChange" />
          <span class="slider"></span>
        </label>
      </div>
    </section>

    <section class="setting-section">
      <div class="section-header">
        <UiIcon name="globe" class="section-icon" />
        <div class="section-title-group">
          <h2 class="section-title">
            {{ $t('general.proxyTitle') }}
          </h2>
          <p class="section-subtitle">
            {{ $t('general.proxySubtitle') }}
          </p>
        </div>
      </div>

      <div class="proxy-section">
        <div class="setting-row" style="border-bottom: none; padding-bottom: 8px;">
          <span class="setting-label">{{ $t('general.enableProxy') }}</span>
          <label class="switch">
            <input v-model="localSettings.proxy.enabled" type="checkbox" @change="emitChange" />
            <span class="slider"></span>
          </label>
        </div>
        <div class="proxy-inputs" :class="{ disabled: !localSettings.proxy.enabled }">
          <div class="proxy-row">
            <div class="input-group flex-grow">
              <label class="input-label">{{ $t('general.proxyHost') }}</label>
              <input
                v-model="localSettings.proxy.host"
                type="text"
                class="text-input"
                placeholder="127.0.0.1"
                :disabled="!localSettings.proxy.enabled"
                @input="emitChange"
              />
            </div>
            <div class="input-group port-input">
              <label class="input-label">{{ $t('general.port') }}</label>
              <input
                v-model.number="localSettings.proxy.port"
                type="number"
                class="text-input"
                placeholder="7897"
                min="1"
                max="65535"
                :disabled="!localSettings.proxy.enabled"
                @input="emitChange"
              />
            </div>
          </div>
          <p class="proxy-hint">
            {{ $t('general.proxyHint') }}
          </p>
        </div>
      </div>
    </section>
  </div>
</template>

<script>
import { appearanceChanged, getAppearanceMode, setAppearanceMode } from '../../js/appearance.mjs';
import { CHAT_ZOOM_OPTIONS, INITIAL_CHAT_ZOOM_EVENT, getInitialChatZoom, setInitialChatZoom } from '../../js/uiZoom.mjs';
import lightIcon from '../../assets/icons/light.svg';
import darkIcon from '../../assets/icons/dark.svg';
import hostIcon from '../../assets/icons/follow_system.svg';
import UiIcon from '../UiIcon.vue';
import SettingDropdown from './SettingDropdown.vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useI18n } from '../../js/i18n.mjs';

export default {
  components: { UiIcon, SettingDropdown },
  name: 'GeneralSetting',
  props: {
    hostName: { type: String, required: true },
    settings: {
      type: Object,
      required: true
    }
  },
  emits: ['update:settings'],
  setup(props, { emit }) {
    const { setLocale, t } = useI18n();
    const appearanceMode = ref(getAppearanceMode());
    const initialChatZoom = ref(getInitialChatZoom());
    const syncInitialChatZoom = () => { initialChatZoom.value = getInitialChatZoom(); };
    onMounted(() => window.addEventListener(INITIAL_CHAT_ZOOM_EVENT, syncInitialChatZoom));
    onBeforeUnmount(() => window.removeEventListener(INITIAL_CHAT_ZOOM_EVENT, syncInitialChatZoom));
    const syncAppearance = () => { appearanceMode.value = getAppearanceMode(); };
    onMounted(() => window.addEventListener(appearanceChanged, syncAppearance));
    onBeforeUnmount(() => window.removeEventListener(appearanceChanged, syncAppearance));
    const appearanceOptions = [
      { mode: 'host', icon: hostIcon },
      { mode: 'light', icon: lightIcon },
      { mode: 'dark', icon: darkIcon }
    ];
    const chatZoomOptions = CHAT_ZOOM_OPTIONS.map(value => ({ value, label: `${value * 100}%` }));
    const languageOptions = computed(() => [
      { value: 'zh-CN', label: t('general.simplifiedChinese') },
      { value: 'id-ID', label: t('general.indonesian') },
      { value: 'en-US', label: t('general.english') },
      { value: 'ja-JP', label: t('general.japanese') },
      { value: 'ko-KR', label: t('general.korean') },
      { value: 'vi-VN', label: t('general.vietnamese') }
    ]);
    const localSettings = ref({
      language: props.settings.language ?? 'zh-CN',
      showPanelOnStart: props.settings.showPanelOnStart ?? true,
      proxy: {
        enabled: props.settings.proxy?.enabled ?? false,
        host: props.settings.proxy?.host ?? '',
        port: props.settings.proxy?.port ?? 0
      }
    });

    watch(() => props.settings, (newVal) => {
      localSettings.value.language = newVal.language ?? 'zh-CN';
      localSettings.value.showPanelOnStart = newVal.showPanelOnStart ?? true;
      localSettings.value.proxy.enabled = newVal.proxy?.enabled ?? false;
      localSettings.value.proxy.host = newVal.proxy?.host ?? '';
      localSettings.value.proxy.port = newVal.proxy?.port ?? 7897;
    }, { deep: true });

    const emitChange = () => {
      emit('update:settings', {
        language: localSettings.value.language,
        showPanelOnStart: localSettings.value.showPanelOnStart,
        proxy: { ...localSettings.value.proxy }
      });
    };

    const selectLanguage = (language) => {
      localSettings.value.language = language;
      setLocale(language);
      emitChange();
    };

    return {
      appearanceMode, appearanceOptions, setAppearanceMode,
      initialChatZoom, chatZoomOptions, setInitialChatZoom,
      localSettings,
      emitChange,
      languageOptions,
      selectLanguage
    };
  }
};
</script>

<style scoped src="../../assets/setting.css"></style>

<style scoped>
.general-setting-icon {
  --section-icon-url: url("../../assets/icons/setting.svg");
}

.general-setting-container {
  padding: 0;
}

.general-setting-container > .setting-section:last-child {
  margin-bottom: 0;
}

.setting-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 0;
  border-bottom: 1px solid var(--ui-line, #f0f0f0);
}

.setting-label {
  font-size: 14px;
  color: var(--ui-text, #333);
}

.appearance-row { flex-wrap: wrap; gap: 10px; }
.appearance-picker { display: flex; flex-wrap: wrap; gap: 4px; }
.appearance-option { position: relative; cursor: pointer; }
.appearance-option input { position: absolute; opacity: 0; }
.appearance-option span {
  display: flex; align-items: center; gap: 6px; padding: 6px 10px;
  border: 1px solid var(--ui-line, #d8dce3); border-radius: 6px; font-size: 13px; color: var(--ui-text, #555);
}
.appearance-option img { width: 15px; height: 15px; }
.appearance-option input:checked + span { color: var(--ui-accent, #4f5fca); border-color: #667eea; background: var(--ui-selected, #eef1ff); }
.appearance-option input:focus-visible + span { outline: 2px solid #667eea; outline-offset: 2px; }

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

/* 设置组 */
.setting-group {
  margin-top: 24px;
}

.group-title {
  font-size: 14px;
  color: var(--ui-text, #333);
  margin-bottom: 16px;
  font-weight: 500;
}

/* 单选按钮组 */
.radio-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.radio-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e8e8e8);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s;
}

.radio-item:hover {
  border-color: var(--ui-line, #d0d0d0);
}

.radio-item.active {
  border-color: #667eea;
  background: var(--ui-canvas, #f8faff);
}

.radio-item input {
  display: none;
}

.radio-circle {
  width: 18px;
  height: 18px;
  border: 2px solid var(--ui-line, #d0d0d0);
  border-radius: 50%;
  flex-shrink: 0;
  margin-top: 2px;
  position: relative;
  transition: all 0.2s;
}

.radio-item.active .radio-circle {
  border-color: #667eea;
}

.radio-item.active .radio-circle::after {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 8px;
  height: 8px;
  background: #667eea;
  border-radius: 50%;
}

.radio-content {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.radio-title {
  font-size: 14px;
  color: var(--ui-text, #333);
  font-weight: 500;
}

.radio-desc {
  font-size: 12px;
  color: var(--ui-secondary, #888);
}

/* 代理设置 */
.proxy-section {
  padding: 0;
}

.proxy-inputs {
  display: flex;
  flex-direction: column;
  gap: 12px;
  transition: opacity 0.2s;
}

.proxy-inputs.disabled {
  opacity: 0.5;
  pointer-events: none;
}

.proxy-row {
  display: flex;
  gap: 12px;
  align-items: flex-end;
}

.flex-grow {
  flex: 1;
}

.port-input {
  width: 90px;
  flex-shrink: 0;
}

.input-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.input-label {
  font-size: 13px;
  color: var(--ui-text, #555);
  font-weight: 500;
}

.text-input {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--ui-line, #ddd);
  border-radius: 6px;
  font-size: 13px;
  color: var(--ui-text, #333);
  background: var(--ui-canvas, #fafafa);
  outline: none;
  transition: border-color 0.2s, background-color 0.2s;
  box-sizing: border-box;
}

.text-input:focus {
  border-color: #667eea;
  background: var(--ui-panel, white);
}

.text-input:disabled {
  background: var(--ui-hover, #f5f5f5);
  color: var(--ui-muted, #aaa);
  cursor: not-allowed;
}

.text-input::placeholder {
  color: var(--ui-muted, #bbb);
}

/* 隐藏 number input 的上下箭头 */
.text-input[type="number"]::-webkit-inner-spin-button,
.text-input[type="number"]::-webkit-outer-spin-button {
  appearance: none;
  -webkit-appearance: none;
  margin: 0;
}
.text-input[type="number"] {
  appearance: textfield;
  -moz-appearance: textfield;
}

.proxy-hint {
  font-size: 12px;
  color: var(--ui-muted, #999);
  margin: 4px 0 0 0;
  line-height: 1.5;
}

</style>
