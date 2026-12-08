<template>
  <div class="mcp-setting-container">
    <div class="section-header">
      <span
        class="section-icon section-icon-mask"
        :style="{ '--section-icon-url': `url(${iconSkill})` }"
        aria-hidden="true"
      ></span>
      <div class="section-title-group">
        <h2 class="section-title">
          {{ $t('settings.skillTitle') }}
        </h2>
        <p class="section-subtitle">
          {{ $t('skill.subtitle') }}
        </p>
      </div>
    </div>

    <div class="toolbar">
      <button class="btn-add-server" :disabled="uploading || !!busyFolder" @click="openUploadDialog">
        <UiIcon name="plus-small" width="14" height="14" />
        {{ uploading ? $t('skill.uploading') : $t('skill.upload') }}
      </button>
      <input
        ref="fileInputRef"
        type="file"
        accept=".zip,application/zip"
        class="hidden-file-input"
        @change="onFileChange"
      />
      <span class="toolbar-tip">{{ $t('skill.zipHint') }}</span>
    </div>

    <p v-if="message" :class="['status-message', messageType === 'success' ? 'success' : 'error']">
      {{ message }}
    </p>

    <div v-if="loading" class="empty-state">
      <p>{{ $t('skill.loading') }}</p>
    </div>

    <div v-else-if="skills.length === 0" class="empty-state">
      <p>{{ $t('skill.empty') }}</p>
    </div>

    <div v-else class="server-list">
      <div
        v-for="skill in skills"
        :key="skill.folder"
        class="server-card"
      >
        <div class="server-header">
          <div class="server-info">
            <div class="skill-text-group">
              <span class="server-name">{{ skill.name || $t('skill.unnamed') }}</span>
              <span class="skill-meta">{{ skill.folder }}{{ skill.description ? ` - ${skill.description}` : '' }}</span>
            </div>
          </div>
          <div class="server-actions">
            <label class="switch switch-sm" :title="$t('skill.toggle')">
              <input
                :checked="skill.enabled !== false"
                type="checkbox"
                :disabled="!!busyFolder || uploading"
                @change="toggleSkill(skill, $event)"
              />
              <span class="slider"></span>
            </label>
            <button
              class="action-btn"
              :disabled="!!busyFolder || uploading"
              :title="$t('skill.openFolder')"
              @click="openSkillFolder(skill)"
            >
              <img :src="iconFolder" class="action-icon" alt="" />
            </button>
            <button
              class="action-btn delete"
              :disabled="skill.builtin || !!busyFolder || uploading"
              :title="skill.builtin ? $t('skill.builtinDeleteDisabled') : $t('common.delete')"
              @click="removeSkillItem(skill)"
            >
              <img :src="iconDelete" class="action-icon" alt="" />
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import UiIcon from '../../../../shared/components/UiIcon.vue';
import { onMounted, ref } from 'vue';
import api from '../js/api.js';
import iconDelete from '../../../../shared/assets/icons/delete.svg';
import iconFolder from '../../../../shared/assets/icons/folder.svg';
import iconSkill from '../../../../shared/assets/icons/skill.svg';
import { t } from '../../i18n/index.js';

export default {
  components: { UiIcon },
  name: 'SkillSetting',
  setup() {
    const loading = ref(false);
    const uploading = ref(false);
    const busyFolder = ref('');
    const skills = ref([]);
    const message = ref('');
    const messageType = ref('success');
    const fileInputRef = ref(null);

    const setMessage = (text, type = 'success') => {
      message.value = text;
      messageType.value = type;
      if (text) {
        setTimeout(() => {
          if (message.value === text) {
            message.value = '';
          }
        }, 2600);
      }
    };

    const loadSkills = async () => {
      loading.value = true;
      try {
        skills.value = await api.getSkills();
      } catch (error) {
        console.error('加载 skills 失败:', error);
        setMessage(error.message || t('skill.loadFailed'), 'error');
      } finally {
        loading.value = false;
      }
    };

    const openUploadDialog = () => {
      if (uploading.value || busyFolder.value) {
        return;
      }
      fileInputRef.value?.click();
    };

    const onFileChange = async (event) => {
      const file = event?.target?.files?.[0];
      if (!file) {
        return;
      }

      if (!file.name.toLowerCase().endsWith('.zip')) {
        setMessage(t('skill.uploadZipOnly'), 'error');
        event.target.value = '';
        return;
      }

      uploading.value = true;
      try {
        const result = await api.uploadSkillPackage(file);
        setMessage(t('skill.uploadSuccess'), 'success');
        await loadSkills();
      } catch (error) {
        console.error('上传 skill 失败:', error);
        setMessage(error.message || t('skill.uploadFailed'), 'error');
      } finally {
        uploading.value = false;
        event.target.value = '';
      }
    };

    const toggleSkill = async (skill, event) => {
      if (busyFolder.value || uploading.value) return;
      const nextEnabled = !!event?.target?.checked;
      busyFolder.value = skill.folder;
      try {
        await api.setSkillEnabled(skill.folder, nextEnabled);
        skill.enabled = nextEnabled;
      } catch (error) {
        console.error('更新 skill 启用状态失败:', error);
        setMessage(error.message || t('skill.updateFailed'), 'error');
        event.target.checked = !nextEnabled;
      } finally {
        busyFolder.value = '';
      }
    };

    const removeSkillItem = async (skill) => {
      if (skill.builtin || busyFolder.value || uploading.value) {
        return;
      }

      busyFolder.value = skill.folder;
      try {
        await api.deleteSkill(skill.folder);
        setMessage(t('skill.deleteSuccess'), 'success');
        skills.value = skills.value.filter((item) => item.folder !== skill.folder);
      } catch (error) {
        console.error('删除 skill 失败:', error);
        setMessage(error.message || t('skill.deleteFailed'), 'error');
      } finally {
        busyFolder.value = '';
      }
    };

    const openSkillFolder = async (skill) => {
      if (busyFolder.value || uploading.value) return;
      busyFolder.value = skill.folder;
      try {
        await api.openSkillFolder(skill.folder);
      } catch (error) {
        console.error('打开 skill 文件夹失败:', error);
        setMessage(error.message || t('skill.openFailed'), 'error');
      } finally {
        busyFolder.value = '';
      }
    };

    onMounted(() => {
      loadSkills();
    });

    return {
      iconSkill,
      iconDelete,
      iconFolder,
      loading,
      uploading,
      busyFolder,
      skills,
      message,
      messageType,
      fileInputRef,
      openUploadDialog,
      onFileChange,
      toggleSkill,
      openSkillFolder,
      removeSkillItem
    };
  }
};
</script>

<style scoped src="../../../../shared/assets/setting.css"></style>

<style scoped>
.mcp-setting-container {
  width: 100%;
}

.action-icon {
  width: 14px;
  height: 14px;
  display: block;
}

.toolbar {
  margin-bottom: 16px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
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

.btn-add-server:hover:not(:disabled) {
  background: #059669;
}

.btn-add-server:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.hidden-file-input {
  display: none;
}

.toolbar-tip {
  font-size: 12px;
  color: var(--ui-secondary, #6b7280);
}

.status-message {
  margin: 0 0 12px 0;
  font-size: 12px;
}

.status-message.success {
  color: var(--ui-success, #059669);
}

.status-message.error {
  color: var(--ui-danger, #dc2626);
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
}

.server-info {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.skill-text-group {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.server-name {
  font-size: 14px;
  font-weight: 500;
  color: var(--ui-text, #111827);
}

.skill-meta {
  font-size: 12px;
  color: var(--ui-secondary, #6b7280);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 620px;
}

.server-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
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

.action-btn:hover:not(:disabled) {
  background: var(--ui-hover, #f5f5f5);
  color: var(--ui-text, #333);
}

.action-btn.delete:hover:not(:disabled) {
  background: var(--ui-hover, #fee2e2);
  color: var(--ui-danger, #dc2626);
  border-color: var(--ui-line, #fecaca);
}

.action-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

.action-btn.delete:disabled {
  background: var(--ui-hover, #f3f4f6);
  border-color: var(--ui-line, #e5e7eb);
}

.action-btn.delete:disabled .action-icon {
  filter: grayscale(1);
  opacity: 0.35;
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
