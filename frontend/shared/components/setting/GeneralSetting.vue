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
        <span class="setting-label">{{ $t('general.language') }}</span>
        <div
          ref="languagePicker"
          class="language-picker"
          @keydown.esc="closeLanguageMenu"
        >
          <button
            type="button"
            class="language-trigger"
            :class="{ open: languageMenuOpen }"
            aria-haspopup="listbox"
            :aria-expanded="languageMenuOpen"
            @click="toggleLanguageMenu"
          >
            <span>{{ selectedLanguageLabel }}</span>
            <span class="language-chevron" aria-hidden="true"></span>
          </button>
          <div v-if="languageMenuOpen" class="language-menu" role="listbox">
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'zh-CN' }"
              role="option"
              :aria-selected="localSettings.language === 'zh-CN'"
              @click="selectLanguage('zh-CN')"
            >
              {{ $t('general.simplifiedChinese') }}
            </button>
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'id-ID' }"
              role="option"
              :aria-selected="localSettings.language === 'id-ID'"
              @click="selectLanguage('id-ID')"
            >
              {{ $t('general.indonesian') }}
            </button>
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'en-US' }"
              role="option"
              :aria-selected="localSettings.language === 'en-US'"
              @click="selectLanguage('en-US')"
            >
              {{ $t('general.english') }}
            </button>
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'ja-JP' }"
              role="option"
              :aria-selected="localSettings.language === 'ja-JP'"
              @click="selectLanguage('ja-JP')"
            >
              {{ $t('general.japanese') }}
            </button>
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'ko-KR' }"
              role="option"
              :aria-selected="localSettings.language === 'ko-KR'"
              @click="selectLanguage('ko-KR')"
            >
              {{ $t('general.korean') }}
            </button>
            <button
              type="button"
              class="language-option"
              :class="{ selected: localSettings.language === 'vi-VN' }"
              role="option"
              :aria-selected="localSettings.language === 'vi-VN'"
              @click="selectLanguage('vi-VN')"
            >
              {{ $t('general.vietnamese') }}
            </button>
          </div>
        </div>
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
import lightIcon from '../../assets/icons/light.svg';
import darkIcon from '../../assets/icons/dark.svg';
import hostIcon from '../../assets/icons/follow_system.svg';
import UiIcon from '../UiIcon.vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useI18n } from '../../js/i18n.mjs';

export default {
  components: { UiIcon },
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
    const syncAppearance = () => { appearanceMode.value = getAppearanceMode(); };
    onMounted(() => window.addEventListener(appearanceChanged, syncAppearance));
    onBeforeUnmount(() => window.removeEventListener(appearanceChanged, syncAppearance));
    const appearanceOptions = [
      { mode: 'host', icon: hostIcon },
      { mode: 'light', icon: lightIcon },
      { mode: 'dark', icon: darkIcon }
    ];
    const languagePicker = ref(null);
    const languageMenuOpen = ref(false);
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

    const selectedLanguageLabel = computed(() => {
      if (localSettings.value.language === 'en-US') return t('general.english');
      if (localSettings.value.language === 'id-ID') return t('general.indonesian');
      if (localSettings.value.language === 'ja-JP') return t('general.japanese');
      if (localSettings.value.language === 'ko-KR') return t('general.korean');
      if (localSettings.value.language === 'vi-VN') return t('general.vietnamese');
      return t('general.simplifiedChinese');
    });

    const closeLanguageMenu = () => {
      languageMenuOpen.value = false;
    };

    const toggleLanguageMenu = () => {
      languageMenuOpen.value = !languageMenuOpen.value;
    };

    const selectLanguage = (language) => {
      localSettings.value.language = language;
      setLocale(language);
      emitChange();
      closeLanguageMenu();
    };

    const handleOutsideClick = (event) => {
      if (languagePicker.value && !languagePicker.value.contains(event.target)) {
        closeLanguageMenu();
      }
    };

    onMounted(() => document.addEventListener('mousedown', handleOutsideClick));
    onBeforeUnmount(() => document.removeEventListener('mousedown', handleOutsideClick));

    return {
      appearanceMode, appearanceOptions, setAppearanceMode,
      languagePicker,
      languageMenuOpen,
      localSettings,
      selectedLanguageLabel,
      emitChange,
      closeLanguageMenu,
      toggleLanguageMenu,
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

.language-picker {
  position: relative;
  width: 148px;
  flex-shrink: 0;
}

.language-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 34px;
  padding: 0 11px;
  border: 1px solid var(--ui-line, #d8dce3);
  border-radius: 6px;
  background: var(--ui-panel, #fff);
  color: var(--ui-text, #333);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
}

.language-trigger:hover,
.language-trigger:focus,
.language-trigger.open {
  border-color: #667eea;
  outline: none;
  box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.12);
}

.language-chevron {
  width: 7px;
  height: 7px;
  margin: -3px 2px 0 10px;
  border-right: 1.5px solid #667085;
  border-bottom: 1.5px solid #667085;
  transform: rotate(45deg);
  transition: transform 0.16s ease;
}

.language-trigger.open .language-chevron {
  margin-top: 3px;
  transform: rotate(225deg);
}

.language-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 30;
  width: 100%;
  padding: 4px;
  border: 1px solid var(--ui-line, #d8dce3);
  border-radius: 6px;
  background: var(--ui-panel, #fff);
  box-shadow: 0 8px 20px rgba(31, 41, 55, 0.14);
  box-sizing: border-box;
}

.language-option {
  display: block;
  width: 100%;
  min-height: 32px;
  padding: 7px 9px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ui-text, #333);
  font-size: 13px;
  line-height: 18px;
  text-align: left;
  cursor: pointer;
}

.language-option:hover,
.language-option:focus {
  background: var(--ui-hover, #f3f5f9);
  outline: none;
}

.language-option.selected {
  background: var(--ui-hover, #eef1ff);
  color: var(--ui-accent, #4f5fca);
  font-weight: 500;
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
