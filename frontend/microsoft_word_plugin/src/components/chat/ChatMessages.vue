<template>
  <div ref="messagesContainer" class="chat-messages">
    <!-- 显示历史记录按钮 -->
    <div v-if="hasHistory && !historyLoaded" class="history-hint" @click="$emit('load-history')">
      <UiIcon name="clock" width="14" height="14" />
      <span>{{ $t('chat.showHistory') }}</span>
    </div>
    <!-- 空状态 -->
    <div v-if="messages.length === 0 && !isLoading" class="empty-state">
      <img class="empty-icon" src="../../../../shared/assets/icons/robot.svg" alt="WenCe AI" />
      <div class="empty-text-container">
        <span class="empty-text">{{ $t('chat.whatCanIDo') }}</span>
        <a href="https://visresearch.github.io/WordAgent/" target="_blank" class="help-icon" :aria-label="$t('chat.documentation')">
          <UiIcon name="help" />
        </a>
      </div>
    </div>
    <!-- 消息列表 -->
    <div
      v-for="(msg, index) in messages"
      :key="index"
      :class="['message-wrapper', msg.role === 'user' ? 'user-wrapper' : 'ai-wrapper']"
    >
      <div :class="['message', msg.role === 'user' ? 'user-message' : 'ai-message']">
        <!-- 选区上下文 -->
        <div v-if="msg.selectionContext && msg.selectionContext.length" class="selection-context">
          <div class="context-header">
            <UiIcon name="document-text" width="12" height="12" />
            <span>{{ $t('chat.selectionRef', { count: msg.selectionContext.length }) }}</span>
          </div>
          <div v-for="(ctx, ctxIdx) in msg.selectionContext" :key="ctxIdx" class="context-item">
            <span class="context-text">{{ formatSelectionContextText(ctx) }}</span>
            <span v-if="ctx.startParaIndex !== undefined" class="context-pos">({{ $t('chat.paragraphRange', { start: ctx.startParaIndex, end: ctx.endParaIndex }) }})</span>
          </div>
        </div>
        <!-- 显示附件文件 -->
        <div v-if="msg.attachedFiles && msg.attachedFiles.length" class="selection-context attached-files-context">
          <div class="context-header">
            <UiIcon name="document-text" width="12" height="12" />
            <span>{{ $t('chat.fileRef', { count: msg.attachedFiles.length }) }}</span>
          </div>
          <div v-for="(file, fileIdx) in msg.attachedFiles" :key="fileIdx" class="context-item">
            <AttachmentThumbnail :file="file" :base-url="attachmentBaseUrl" />
            <span class="context-text">{{ file.filename || file.name || $t('chat.unknownFile') }}</span>
            <span v-if="file.size" class="context-pos">({{ formatFileSize(file.size) }})</span>
          </div>
        </div>
        <div class="message-content">
          <span
            v-if="msg.role === 'assistant' && !msg.content && !msg.thinking && !msg.statusText && !(msg.contentParts && msg.contentParts.length > 0) && isLoading"
            class="typing"
          >{{ $t('chat.preparing') }}</span>
          <span v-if="msg.statusText" class="typing">{{ msg.statusText }}</span>
          <!-- Thinking 块 -->
          <div v-if="msg.thinking" class="thinking-block" :class="{ expanded: msg.thinkingExpanded }">
            <div class="thinking-header" @click="toggleThinking(index)">
              <UiIcon name="clock" class="thinking-icon" width="16" height="16" />
              <span class="thinking-label">{{ msg.thinkingDone ? $t('chat.thinkingDone') : $t('chat.thinking') }}</span>
              <UiIcon
                name="chevron-down"
                class="thinking-arrow"
                :class="{ rotated: msg.thinkingExpanded }"
                width="12"
                height="12"
              />
            </div>
            <!-- eslint-disable-next-line vue/no-v-html -->
            <div
              v-show="msg.thinkingExpanded"
              class="thinking-content markdown-body"
              :ref="setThinkingContentRef(index)"
              @scroll="onThinkingContentScroll(index, $event)"
              v-html="renderMarkdown(msg.thinking)"
            ></div>
          </div>
          <!-- 用户消息 -->
          <span v-if="msg.role === 'user'">{{ msg.content }}</span>
          <!-- AI 消息 contentParts -->
          <template v-else>
            <template v-if="msg.contentParts && msg.contentParts.length > 0">
              <div v-for="(part, partIndex) in msg.contentParts" :key="partIndex">
                <div v-if="part.type === 'status'" class="status-line">
                  <span class="typing">{{ part.content }}</span>
                  <span v-if="part.loading" class="loading-spinner"></span>
                </div>
                <div v-else-if="part.type === 'mcp'" class="mcp-inline-wrap">
                  <div class="status-line mcp-inline-head">
                    <button
                      class="mcp-inline-toggle"
                      :aria-label="isMcpExpanded(index, partIndex) ? $t('chat.collapseMcp') : $t('chat.expandMcp')"
                      @click="toggleMcpExpand(index, partIndex)"
                    >
                      <UiIcon
                        name="triangle-right"
                        class="mcp-toggle-icon"
                        :class="{ expanded: isMcpExpanded(index, partIndex) }"
                        width="12"
                        height="12"
                      />
                    </button>
                    <span class="typing" :class="{ 'mcp-error-text': part.isError }">
                      {{ part.preview || $t('chat.callMcp', { name: part.toolName || 'unknown_tool' }) }}
                    </span>
                  </div>
                  <div v-if="isMcpExpanded(index, partIndex)" class="mcp-inline-detail">
                    <div class="typing mcp-inline-label">{{ $t('chat.arguments') }}</div>
                    <pre class="mcp-inline-pre">{{ part.argsText || $t('chat.noArguments') }}</pre>
                    <div class="typing mcp-inline-label">{{ $t('chat.toolOutput') }}</div>
                    <div class="mcp-inline-output markdown-body" v-html="renderMarkdown(part.outputText || $t('chat.noOutput'))"></div>
                  </div>
                </div>
                <!-- Tool 输出压缩信息 -->
                <UserQuestion
                  v-else-if="part.type === 'ask_user'"
                  :request="part.request"
                  :response="part.response || null"
                  :disabled="isLoading || questionBusy || !part.pending"
                  :readonly="!part.pending"
                  @answer="$emit('answer-question', $event)"
                />
                <div v-else-if="part.type === 'tool_compress'" class="tool-compress-line">
                  <span class="tool-compress-icon">📦</span>
                  <span class="tool-compress-text">{{ part.content }}</span>
                </div>
                <!-- eslint-disable-next-line vue/no-v-html -->
                <div v-else-if="part.type === 'text'" class="markdown-body" v-html="renderMarkdown(part.content)"></div>
              </div>
            </template>
            <!-- eslint-disable-next-line vue/no-v-html -->
            <div v-else-if="msg.content" class="markdown-body" v-html="renderMarkdown(msg.content)"></div>
          </template>
        </div>
      </div>
      <!-- AI 消息操作按钮 -->
      <div v-if="msg.role === 'assistant' && msg.content && !isLoading" class="message-icon-actions">
        <div class="icon-btn-wrapper">
          <button class="icon-btn" @click="$emit('insert-to-word', msg)">
            <UiIcon name="insert-document" width="14" height="14" />
          </button>
          <span class="icon-tooltip">{{ $t('chat.outputDocument') }}</span>
        </div>
        <div class="icon-btn-wrapper">
          <button class="icon-btn" @click="$emit('copy', msg.content)">
            <UiIcon name="copy" width="14" height="14" />
          </button>
          <span class="icon-tooltip">{{ $t('common.copy') }}</span>
        </div>
        <div class="icon-btn-wrapper">
          <button class="icon-btn" @click="$emit('retry', index)">
            <UiIcon name="retry" width="14" height="14" />
          </button>
          <span class="icon-tooltip">{{ $t('common.retry') }}</span>
        </div>
      </div>
    </div>
    <!-- 图片右键菜单 -->
    <div v-if="imgMenuVisible" class="img-context-menu" :style="{ top: imgMenuY + 'px', left: imgMenuX + 'px' }">
      <div class="img-menu-item" @click="copyImage">{{ $t('chat.copyImage') }}</div>
      <div class="img-menu-item" @click="saveImage">{{ $t('chat.saveImage') }}</div>
    </div>
  </div>
</template>

<script>
import AttachmentThumbnail from '../../../../shared/components/AttachmentThumbnail.vue';
import api from '../js/api.js';
import UiIcon from '../../../../shared/components/UiIcon.vue';
import MarkdownIt from 'markdown-it';
import { katex } from '@mdit/plugin-katex';
import 'katex/dist/katex.min.css';
import '../../../../shared/assets/chatMath.css';
import { getUiRect, getUiZoom } from '../../../../shared/js/uiZoom.mjs';
import { createChatMarkdownRenderer } from '../../../../shared/js/chatMarkdown.mjs';
import UserQuestion from './UserQuestion.vue';
import { t } from '../../i18n/index.js';

const renderMarkdown = createChatMarkdownRenderer(MarkdownIt, katex);

export default {
  name: 'ChatMessages',
  components: { UiIcon, UserQuestion, AttachmentThumbnail },
  props: {
    questionBusy: { type: Boolean, default: false },
    messages: { type: Array, required: true },
    isLoading: { type: Boolean, default: false },
    hasHistory: { type: Boolean, default: false },
    historyLoaded: { type: Boolean, default: false }
  },
  emits: ['load-history', 'insert-to-word', 'copy', 'retry', 'revert', 'toggle-thinking', 'answer-question'],
  data() {
    return {
      imgMenuVisible: false,
      imgMenuX: 0,
      imgMenuY: 0,
      _contextImg: null,
      mcpExpandedMap: {},
      thinkingContentRefs: {},
      thinkingAutoScrollState: {}
    };
  },
  computed: {
    attachmentBaseUrl() {
      return api.getConfig().baseURL;
    },
    thinkingWatchSignature() {
      return this.messages.map((msg, index) => {
        const thinkingLength = msg?.thinking ? msg.thinking.length : 0;
        const expanded = msg?.thinkingExpanded ? 1 : 0;
        return `${index}:${expanded}:${thinkingLength}`;
      }).join('|');
    }
  },
  watch: {
    thinkingWatchSignature() {
      this.$nextTick(() => {
        this.messages.forEach((msg, index) => {
          if (msg?.thinking && msg.thinkingExpanded) {
            this.scrollThinkingToBottom(index);
          }
        });
      });
    }
  },
  mounted() {
    this.$refs.messagesContainer?.addEventListener('contextmenu', this.handleImgContextMenu);
    document.addEventListener('click', this.hideImgMenu);
  },
  beforeUnmount() {
    this.$refs.messagesContainer?.removeEventListener('contextmenu', this.handleImgContextMenu);
    document.removeEventListener('click', this.hideImgMenu);
  },
  methods: {
    formatSelectionContextText(ctx) {
      if (!ctx) {
        return t('chat.selection');
      }
      if (ctx.startText || ctx.endText) {
        const start = ctx.startText || ctx.preview || ctx.docName || t('chat.selection');
        return ctx.endText ? `${start} → ${ctx.endText}` : start;
      }
      return ctx.preview || ctx.docName || t('chat.selection');
    },
    formatFileSize(bytes) {
      if (!bytes || bytes === 0) {
        return '0 B';
      }
      const k = 1024;
      const sizes = ['B', 'KB', 'MB', 'GB'];
      const i = Math.floor(Math.log(bytes) / Math.log(k));
      return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
    },
    handleImgContextMenu(e) {
      const img = e.target.closest('img');
      if (!img || !img.closest('.markdown-body')) return;
      e.preventDefault();
      this._contextImg = img;
      const rect = getUiRect(this.$refs.messagesContainer);
      this.imgMenuX = e.clientX / getUiZoom() - rect.left;
      this.imgMenuY = e.clientY / getUiZoom() - rect.top;
      this.imgMenuVisible = true;
    },
    hideImgMenu() {
      this.imgMenuVisible = false;
    },
    async copyImage() {
      this.imgMenuVisible = false;
      const img = this._contextImg;
      if (!img) return;
      try {
        if (navigator.clipboard && typeof ClipboardItem !== 'undefined') {
          const canvas = document.createElement('canvas');
          canvas.width = img.naturalWidth;
          canvas.height = img.naturalHeight;
          canvas.getContext('2d').drawImage(img, 0, 0);
          const blob = await new Promise(r => canvas.toBlob(r, 'image/png'));
          await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
          return;
        }
      } catch (_) { /* fallback */ }
      try {
        const range = document.createRange();
        range.selectNode(img);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        document.execCommand('copy');
        sel.removeAllRanges();
      } catch (e) {
        console.error('复制图片失败:', e);
        alert(t('chat.copyImageFailed'));
      }
    },
    saveImage() {
      this.imgMenuVisible = false;
      const img = this._contextImg;
      if (!img) return;
      const a = document.createElement('a');
      a.href = img.src;
      a.download = 'chart.png';
      a.click();
    },
    renderMarkdown,
    toggleThinking(index) {
      this.$emit('toggle-thinking', index);
      this.$nextTick(() => {
        if (this.messages[index]?.thinkingExpanded) {
          this.thinkingAutoScrollState[index] = true;
          this.scrollThinkingToBottom(index, { force: true });
        }
      });
    },
    onThinkingContentScroll(index, event) {
      const el = event?.target;
      if (!el) return;
      const distanceToBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
      this.thinkingAutoScrollState[index] = distanceToBottom <= 24;
    },
    scrollThinkingToBottom(index, { force = false } = {}) {
      const refs = this.thinkingContentRefs[index];
      const el = Array.isArray(refs) ? refs[0] : refs;
      if (!el) return;
      if (!force && this.thinkingAutoScrollState[index] === false) return;
      el.scrollTop = el.scrollHeight;
    },
    setThinkingContentRef(index) {
      return (el) => {
        if (el) {
          this.thinkingContentRefs[index] = el;
          if (!(index in this.thinkingAutoScrollState)) {
            this.thinkingAutoScrollState[index] = true;
          }
        } else {
          delete this.thinkingContentRefs[index];
          delete this.thinkingAutoScrollState[index];
        }
      };
    },
    _mcpKey(msgIndex, partIndex) {
      return `${msgIndex}-${partIndex}`;
    },
    isMcpExpanded(msgIndex, partIndex) {
      return !!this.mcpExpandedMap[this._mcpKey(msgIndex, partIndex)];
    },
    toggleMcpExpand(msgIndex, partIndex) {
      const key = this._mcpKey(msgIndex, partIndex);
      this.mcpExpandedMap[key] = !this.mcpExpandedMap[key];
    }
  }
};
</script>

<style scoped>
.chat-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.chat-messages::-webkit-scrollbar {
  width: 6px;
}
.chat-messages::-webkit-scrollbar-track {
  background: transparent;
}
.chat-messages::-webkit-scrollbar-thumb {
  background: var(--ui-control, #c5cdd8);
  border-radius: 2px;
}

.history-hint {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 12px;
  margin-bottom: 4px;
  color: var(--ui-secondary, #666);
  font-size: 13px;
  cursor: pointer;
  transition: color 0.2s ease;
  user-select: none;
}
.history-hint:hover {
  color: var(--ui-accent, #1a73e8);
}

.empty-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  opacity: 0.5;
}
.empty-icon {
  width: 64px;
  height: 64px;
  color: var(--ui-muted, #999);
}
.empty-text-container {
  display: flex;
  align-items: center;
  gap: 4px;
}
.empty-text {
  font-size: 14px;
  color: var(--ui-muted, #999);
  font-weight: 500;
  user-select: none;
}
.help-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  color: var(--ui-accent, #667eea);
  cursor: pointer;
  transition: all 0.2s ease;
  text-decoration: none;
}
.help-icon:hover {
  color: var(--ui-accent, #5568d3);
  transform: scale(1.15);
}
.help-icon svg {
  width: 100%;
  height: 100%;
}

/* Thinking block */
.thinking-block {
  margin-bottom: 8px;
  border-radius: 8px;
  background: linear-gradient(135deg, var(--ui-canvas, #f8f9fc) 0%, var(--ui-hover, #f0f4ff) 100%);
  border: 1px solid var(--ui-line, #e0e6f6);
  overflow: hidden;
  transition: all 0.3s ease;
}
.thinking-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  cursor: pointer;
  user-select: none;
  transition: background 0.2s;
}
.thinking-header:hover {
  background: rgba(102, 126, 234, 0.08);
}
.thinking-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  color: var(--ui-accent, #667eea);
  animation: pulse 2s ease-in-out infinite;
}
.thinking-block:not(.expanded) .thinking-icon {
  animation: none;
}
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}
.thinking-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--ui-secondary, #5a6378);
  flex: 1;
}
.thinking-duration {
  font-size: 11px;
  color: var(--ui-muted, #8893a7);
  margin-right: 4px;
}
.thinking-arrow {
  color: var(--ui-muted, #8893a7);
  transition: transform 0.3s ease;
}
.thinking-arrow.rotated {
  transform: rotate(180deg);
}
.thinking-content {
  padding: 0 12px 12px 40px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--ui-secondary, #5a6378);
  word-wrap: break-word;
  max-height: 300px;
  overflow-y: auto;
  border-top: 1px solid var(--ui-line, #e8ecf4);
  padding-top: 10px;
}

/* Messages */
.message-wrapper {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
}
.user-wrapper {
  align-items: flex-end;
}
.ai-wrapper {
  align-items: flex-start;
}

.status-line {
  margin: 4px 0;
  padding: 2px 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.mcp-inline-wrap {
  margin: 4px 0;
}

.mcp-inline-head {
  gap: 6px;
}

.mcp-inline-toggle {
  width: 16px;
  height: 16px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--ui-secondary, #888);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.mcp-inline-toggle:hover {
  color: var(--ui-secondary, #666);
}

.mcp-toggle-icon {
  transition: transform 0.2s ease;
}

.mcp-toggle-icon.expanded {
  transform: rotate(90deg);
}

.mcp-inline-detail {
  margin: 2px 0 6px 22px;
}

.mcp-inline-label {
  margin: 2px 0;
}

.mcp-inline-pre {
  margin: 0;
  padding: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--ui-secondary, #888);
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 220px;
  overflow-y: auto;
  font-family: inherit;
}

.mcp-inline-output {
  margin: 0;
  padding: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--ui-secondary, #888);
  max-height: 260px;
  overflow-y: auto;
}

.mcp-inline-output :deep(p) {
  margin: 0 0 6px 0;
}

.mcp-inline-output :deep(p:last-child) {
  margin-bottom: 0;
}

.mcp-inline-output :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 4px;
}

.mcp-error-text {
  color: var(--ui-secondary, #888);
}

.loading-spinner {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid var(--ui-line, #e0e0e0);
  border-top-color: #667eea;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to { transform: rotate(360deg); }
}

.message {
  max-width: 90%;
  padding: 6px 8px;
  border-radius: 8px;
  line-height: 1.4;
  font-size: 12px;
}
.user-message {
  align-self: flex-end;
  background: var(--ui-selected, #c7d1ff);
  color: var(--ui-text, #333);
  border-bottom-right-radius: 4px;
}
.ai-message {
  align-self: flex-start;
  background: transparent;
  color: var(--ui-text, #333);
  box-shadow: none;
  padding: 0;
  max-width: 100%;
}
.message-content {
  word-wrap: break-word;
}

/* Markdown styles */
.message-content :deep(.markdown-body) {
  font-size: 12px;
  line-height: 1.6;
}
.message-content :deep(.markdown-body) img {
  max-width: 100%;
  height: auto;
  border-radius: 6px;
  margin: 8px 0;
}
.message-content :deep(.markdown-body) p {
  margin: 0 0 8px 0;
}
.message-content :deep(.markdown-body) p:last-child {
  margin-bottom: 0;
}
.message-content :deep(.markdown-body) h1,
.message-content :deep(.markdown-body) h2,
.message-content :deep(.markdown-body) h3 {
  margin: 12px 0 8px 0;
  font-weight: 600;
  line-height: 1.3;
}
.message-content :deep(.markdown-body) h1 { font-size: 1.4em; }
.message-content :deep(.markdown-body) h2 { font-size: 1.25em; }
.message-content :deep(.markdown-body) h3 { font-size: 1.1em; }
.message-content :deep(.markdown-body) ul,
.message-content :deep(.markdown-body) ol {
  margin: 6px 0;
  padding-left: 24px;
}
.message-content :deep(.markdown-body) ul { list-style-type: disc; }
.message-content :deep(.markdown-body) ol { list-style-type: decimal; }
.message-content :deep(.markdown-body) li { margin: 4px 0; padding-left: 4px; }
.message-content :deep(.markdown-body) code {
  background: rgba(0, 0, 0, 0.06);
  padding: 2px 4px;
  border-radius: 3px;
  font-family: 'Monaco', 'Menlo', 'Consolas', monospace;
  font-size: 0.9em;
}
.message-content :deep(.markdown-body) pre {
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 10px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 8px 0;
}
.message-content :deep(.markdown-body) pre code {
  background: none;
  padding: 0;
  color: inherit;
  font-size: 11px;
}
.message-content :deep(.markdown-body) blockquote {
  margin: 8px 0;
  padding: 4px 12px;
  border-left: 3px solid #667eea;
  background: rgba(102, 126, 234, 0.08);
  color: var(--ui-text, #555);
}
.message-content :deep(.markdown-body) a {
  color: var(--ui-accent, #667eea);
  text-decoration: none;
}
.message-content :deep(.markdown-body) a:hover {
  text-decoration: underline;
}
.message-content :deep(.markdown-body) table {
  border-collapse: collapse;
  margin: 8px 0;
  width: 100%;
}
.message-content :deep(.markdown-body) th,
.message-content :deep(.markdown-body) td {
  border: 1px solid var(--ui-line, #ddd);
  padding: 6px 8px;
  text-align: left;
}
.message-content :deep(.markdown-body) th {
  background: var(--ui-hover, #f5f5f5);
  font-weight: 600;
}
.message-content :deep(.markdown-body) strong {
  font-weight: 700;
  color: var(--ui-text, #222);
}

/* Action icons */
.message-icon-actions {
  display: flex;
  flex-direction: row;
  gap: 2px;
}
.icon-btn-wrapper {
  position: relative;
}
.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  color: var(--ui-muted, #999);
  transition: all 0.15s ease;
}
.icon-btn:hover {
  background: var(--ui-hover, #f0f0f0);
  color: var(--ui-text, #333);
}
.icon-tooltip {
  position: absolute;
  left: 50%;
  bottom: 100%;
  transform: translateX(-50%);
  padding: 3px 6px;
  background: var(--ui-panel, white);
  color: var(--ui-text, #333);
  font-size: 10px;
  border-radius: 4px;
  white-space: nowrap;
  opacity: 0;
  visibility: hidden;
  transition: opacity 0.2s, visibility 0.2s;
  pointer-events: none;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  border: 1px solid var(--ui-line, #e0e0e0);
  margin-bottom: 4px;
}
.icon-btn-wrapper:hover .icon-tooltip {
  opacity: 1;
  visibility: visible;
}

.typing {
  color: var(--ui-secondary, #888);
}

/* Selection context */
.selection-context {
  padding: 2px;
  margin-bottom: 8px;
  font-size: 11px;
}
.context-header {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--ui-accent, #5566cc);
  font-weight: 500;
  margin-bottom: 4px;
}
.attached-files-context .context-item {
  background: var(--ui-hover, #f0f0f0);
}

/* 引用选区 */
.selection-context:not(.attached-files-context) .context-item {
  padding-left: 0;
}
.context-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px 4px 4px;
  background: var(--ui-canvas, #f7f8fa);
  border-radius: 4px;
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.4;
}
.context-text {
  color: var(--ui-text, #333);
  word-break: break-all;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.context-pos {
  color: var(--ui-muted, #999);
  font-size: 10px;
  white-space: nowrap;
  flex-shrink: 0;
}

.img-context-menu {
  position: absolute;
  z-index: 1000;
  background: var(--ui-panel, #fff);
  border: 1px solid var(--ui-line, #e0e0e0);
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  padding: 4px 0;
  min-width: 100px;
}

.img-menu-item {
  padding: 6px 16px;
  font-size: 12px;
  color: var(--ui-text, #333);
  cursor: pointer;
  white-space: nowrap;
}

.img-menu-item:hover {
  background: var(--ui-hover, #f0f0f0);
}

/* Tool output compression display */
.tool-compress-line {
  margin: 4px 0;
  padding: 4px 8px;
  background: linear-gradient(135deg, var(--ui-canvas, #fff9e6) 0%, var(--ui-warning-bg, #fff3cd) 100%);
  border: 1px solid #ffc107;
  border-radius: 6px;
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 11px;
  color: var(--ui-secondary, #856404);
}

.tool-compress-icon {
  flex-shrink: 0;
  font-size: 12px;
}

.tool-compress-text {
  word-break: break-word;
  line-height: 1.4;
}
</style>
