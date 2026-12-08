<template>
  <div class="session-container">
    <!-- 标题栏 -->
    <div class="session-title-bar">
      <span>{{ $t('session.title') }}</span>
    </div>
    <!-- 新聊天按钮 -->
    <div class="new-chat-section">
      <button class="new-chat-btn" :disabled="busy" @click="createNewSession">
        <UiIcon name="plus" width="16" height="16" />
        <span>{{ $t('session.newChat') }}</span>
      </button>
    </div>

    <!-- 会话列表 -->
    <div class="session-list">
      <!-- 加载状态 -->
      <div v-if="isLoading" class="loading-state">
        <div class="loading-spinner"></div>
        <span>{{ $t('common.loading') }}</span>
      </div>

      <!-- 空状态 -->
      <div v-else-if="sessions.length === 0" class="empty-state">
        <UiIcon name="empty-document" class="empty-icon" width="48" height="48" />
        <span>{{ $t('session.empty') }}</span>
      </div>

      <!-- 会话项列表 -->
      <div v-else class="sessions-wrapper">
        <div 
          v-for="session in sortedSessions" 
          :key="session.id"
          :class="['session-item', { active: session.id === currentSessionId, 'session-disabled': busy }]"
          :aria-disabled="busy"
          @click="selectSession(session)"
        >
          <div class="session-content">
            <div class="session-title">
              {{ session.title || $t('session.newConversation') }}
            </div>
            <div class="session-preview">
              {{ session.preview || $t('session.noMessages') }}
            </div>
          </div>
          <div class="session-actions">
            <button class="action-btn" :title="$t('session.rename')" @click.stop="renameSession(session)">
              <UiIcon name="pencil" width="12" height="12" />
            </button>
            <button class="action-btn delete-btn" :disabled="busy" :title="$t('common.delete')" @click.stop="deleteSession(session)">
              <UiIcon name="trash" width="12" height="12" />
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 重命名对话框 -->
    <div v-if="showRenameDialog" class="dialog-overlay" @click.self="closeRenameDialog">
      <div class="rename-dialog">
        <div class="dialog-header">
          {{ $t('session.renameTitle') }}
        </div>
        <input 
          ref="renameInput" 
          v-model="renameValue" 
          type="text" 
          class="rename-input"
          :placeholder="$t('session.renamePlaceholder')"
          @keyup.enter="confirmRename"
        />
        <div class="dialog-actions">
          <button class="dialog-btn cancel-btn" @click="closeRenameDialog">
            {{ $t('common.cancel') }}
          </button>
          <button class="dialog-btn confirm-btn" @click="confirmRename">
            {{ $t('common.confirm') }}
          </button>
        </div>
      </div>
    </div>

    <!-- 删除确认对话框 -->
    <div v-if="showDeleteDialog" class="dialog-overlay" @click.self="closeDeleteDialog">
      <div class="delete-dialog">
        <div class="dialog-header">
          {{ $t('session.deleteTitle') }}
        </div>
        <div class="dialog-content">
          {{ $t('session.deleteBody') }}
        </div>
        <div class="dialog-actions">
          <button class="dialog-btn cancel-btn" @click="closeDeleteDialog">
            {{ $t('common.cancel') }}
          </button>
          <button class="dialog-btn delete-confirm-btn" @click="confirmDelete">
            {{ $t('common.delete') }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import UiIcon from '../../../../shared/components/UiIcon.vue';
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue';
import api from '../js/api.js';
import { t } from '../../i18n/index.js';

export default {
  components: { UiIcon },
  name: 'SessionPane',
  props: {
    busy: { type: Boolean, default: false },
    currentSessionId: {
      type: String,
      default: null
    }
  },
  emits: ['select-session', 'create-session'],
  setup(props, { emit }) {
    const isLoading = ref(false);
    const sessions = ref([]);
    
    // 重命名对话框
    const showRenameDialog = ref(false);
    const renameValue = ref('');
    const renameTarget = ref(null);
    const renameInput = ref(null);
    
    // 删除对话框
    const showDeleteDialog = ref(false);
    const deleteTarget = ref(null);

    // 按修改时间排序的会话列表（后端已排序，这里做兜底）
    const sortedSessions = computed(() => {
      return [...sessions.value].sort((a, b) => 
        new Date(b.updatedAt) - new Date(a.updatedAt)
      );
    });

    // 加载会话列表
    const loadSessions = async () => {
      isLoading.value = true;
      try {
        const result = await api.getSessions({ limit: 100 });
        if (result.success && result.data?.sessions) {
          sessions.value = result.data.sessions;
        } else {
          console.warn('加载会话列表失败:', result.error);
          sessions.value = [];
        }
      } catch (error) {
        console.error('加载会话列表失败:', error);
        sessions.value = [];
      } finally {
        isLoading.value = false;
      }
    };

    // 创建新会话
    const createNewSession = async () => {
      if (props.busy) return;
      try {
        const result = await api.createSession({
          title: t('session.newConversation')
        });

        if (result.success && result.data?.session) {
          const newSession = result.data.session;
          sessions.value.unshift(newSession);
          emit('create-session', newSession);
        } else {
          console.error('创建会话失败:', result.error);
        }
      } catch (error) {
        console.error('创建会话失败:', error);
      }
    };

    // 选择会话
    const selectSession = (session) => {
      if (props.busy) return;
      emit('select-session', session);
    };

    // 重命名会话
    const renameSession = (session) => {
      renameTarget.value = session;
      renameValue.value = session.title || '';
      showRenameDialog.value = true;
      nextTick(() => {
        renameInput.value?.focus();
        renameInput.value?.select();
      });
    };

    const closeRenameDialog = () => {
      showRenameDialog.value = false;
      renameTarget.value = null;
      renameValue.value = '';
    };

    const confirmRename = async () => {
      if (!renameTarget.value || !renameValue.value.trim()) {
        return;
      }
      
      try {
        const result = await api.renameSessionApi(renameTarget.value.id, renameValue.value.trim());
        if (result.success && result.data?.session) {
          // 更新本地列表中的标题
          const target = sessions.value.find(s => s.id === renameTarget.value.id);
          if (target) {
            target.title = result.data.session.title;
          }
        } else {
          console.error('重命名失败:', result.error);
        }
        closeRenameDialog();
      } catch (error) {
        console.error('重命名失败:', error);
      }
    };

    // 删除会话
    const deleteSession = (session) => {
      if (props.busy) return;
      deleteTarget.value = session;
      showDeleteDialog.value = true;
    };

    const closeDeleteDialog = () => {
      showDeleteDialog.value = false;
      deleteTarget.value = null;
    };

    const confirmDelete = async () => {
      if (props.busy) return;
      if (!deleteTarget.value) {
        return;
      }
      
      try {
        const result = await api.deleteSessionApi(deleteTarget.value.id);
        if (result.success) {
          const index = sessions.value.findIndex(s => s.id === deleteTarget.value.id);
          if (index > -1) {
            sessions.value.splice(index, 1);
          }
          
          // 如果删除的是当前会话，切换到最新会话或清空
          if (props.currentSessionId === deleteTarget.value.id) {
            if (sessions.value.length > 0) {
              const latest = sortedSessions.value[0];
              emit('select-session', latest);
            } else {
              emit('select-session', { id: null, title: null });
            }
          }
        } else {
          console.error('删除失败:', result.error);
        }
        closeDeleteDialog();
      } catch (error) {
        console.error('删除失败:', error);
      }
    };

    // 监听同页面的会话创建/更新事件（AIChatPane 自动创建会话时通知刷新列表）
    const onSessionCreated = () => {
      loadSessions();
    };

    onMounted(() => {
      loadSessions();

      // 监听会话创建/更新事件
      window.addEventListener('session-created', onSessionCreated);
      window.addEventListener('session-updated', onSessionCreated);
    });

    onBeforeUnmount(() => {
      window.removeEventListener('session-created', onSessionCreated);
      window.removeEventListener('session-updated', onSessionCreated);
    });

    return {
      isLoading,
      sessions,
      sortedSessions,
      showRenameDialog,
      renameValue,
      renameInput,
      showDeleteDialog,
      createNewSession,
      selectSession,
      renameSession,
      closeRenameDialog,
      confirmRename,
      deleteSession,
      closeDeleteDialog,
      confirmDelete
    };
  }
};
</script>

<style scoped>
.session-disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

button:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.session-container {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--ui-canvas, #f7f8fa);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
}

.session-title-bar {
  padding: 10px 16px;
  font-size: 14px;
  font-weight: 600;
  color: var(--ui-text, #333);
  background: var(--ui-panel, #fff);
  border-bottom: 1px solid var(--ui-line, #e8e8e8);
  flex-shrink: 0;
}

/* 新聊天按钮区域 */
.new-chat-section {
  padding: 12px 16px;
  background: var(--ui-canvas, #f7f8fa);
  flex-shrink: 0;
}

.new-chat-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  padding: 10px 16px;
  background: var(--ui-panel, white);
  color: var(--ui-text, #333);
  border: 1px solid var(--ui-line, #d0d0d0);
  border-radius: 8px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.new-chat-btn:hover {
  background: var(--ui-canvas, #f8f8f8);
  border-color: #999;
}

/* 会话列表 */
.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 16px 16px;
}

.session-list::-webkit-scrollbar {
  width: 6px;
}

.session-list::-webkit-scrollbar-track {
  background: transparent;
}

.session-list::-webkit-scrollbar-thumb {
  background: var(--ui-control, #c5cdd8);
  border-radius: 2px;
}

.sessions-wrapper {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* 会话项 */
.session-item {
  display: flex;
  align-items: flex-start;
  padding: 12px;
  background: var(--ui-panel, white);
  border: 1px solid var(--ui-line, #e8e8e8);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s;
}

.session-item:hover {
  border-color: var(--ui-line, #d0d0d0);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.session-item.active {
  border-color: #999;
  background: var(--ui-canvas, #f8f8f8);
}

.session-content {
  flex: 1;
  min-width: 0;
}

.session-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--ui-text, #333);
  margin-bottom: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-preview {
  font-size: 11px;
  color: var(--ui-secondary, #888);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-actions {
  display: flex;
  gap: 4px;
  opacity: 0;
  transition: opacity 0.2s;
}

.session-item:hover .session-actions {
  opacity: 1;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 4px;
  color: var(--ui-secondary, #888);
  cursor: pointer;
  transition: all 0.15s;
}

.action-btn:hover {
  background: var(--ui-hover, #f0f0f0);
  color: var(--ui-text, #333);
}

.action-btn.delete-btn:hover {
  background: var(--ui-hover, #fff0f0);
  color: var(--ui-danger, #e74c3c);
}

/* 加载状态 */
.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px;
  color: var(--ui-secondary, #888);
  font-size: 12px;
  gap: 12px;
}

.loading-spinner {
  width: 24px;
  height: 24px;
  border: 2px solid var(--ui-line, #e0e0e0);
  border-top-color: #666;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* 空状态 */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  color: var(--ui-secondary, #888);
  text-align: center;
}

.empty-icon {
  color: #ddd;
  margin-bottom: 16px;
}

.empty-state span {
  font-size: 13px;
}

/* 对话框通用样式 */
.dialog-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.rename-dialog,
.delete-dialog {
  background: var(--ui-panel, white);
  border-radius: 12px;
  padding: 20px;
  width: 280px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
}

.dialog-header {
  font-size: 14px;
  font-weight: 600;
  color: var(--ui-text, #333);
  margin-bottom: 16px;
}

.dialog-content {
  font-size: 12px;
  color: var(--ui-secondary, #666);
  margin-bottom: 20px;
  line-height: 1.5;
}

.rename-input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  font-size: 13px;
  outline: none;
  box-sizing: border-box;
  margin-bottom: 16px;
  transition: border-color 0.2s;
}

.rename-input:focus {
  border-color: #666;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.dialog-btn {
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.cancel-btn {
  background: var(--ui-hover, #f0f0f0);
  color: var(--ui-secondary, #666);
}

.cancel-btn:hover {
  background: var(--ui-control, #e0e0e0);
}

.confirm-btn {
  background: #667eea;
  color: white;
}

.confirm-btn:hover {
  background: #5a6fd6;
}

.delete-confirm-btn {
  background: #e74c3c;
  color: white;
}

.delete-confirm-btn:hover {
  background: #c0392b;
}
</style>
