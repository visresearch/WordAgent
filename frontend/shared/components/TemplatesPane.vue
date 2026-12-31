<template>
  <main class="templates-pane">
    <header class="templates-header section-header">
      <div>
        <button v-if="selected" type="button" class="template-back" :disabled="saving" @click="closeDetails">
          <span aria-hidden="true">←</span> {{ $t('templates.back') }}
        </button>
        <h1 ref="heading" tabindex="-1">{{ selected?.name || $t('templates.title') }}</h1>
      </div>
      <button v-if="!selected" type="button" class="template-button" :disabled="loading" @click="loadTemplates">
        {{ $t('common.refresh') }}
      </button>
    </header>

    <section ref="body" class="templates-body" :aria-busy="loading">
      <p v-if="error" class="template-error" role="alert">{{ error }}</p>
      <p v-if="loading" class="template-state" role="status">{{ $t('common.loading') }}</p>

      <div v-else-if="selected" class="template-detail">
        <section class="template-panel">
          <header>
            <h2>{{ $t('templates.preview') }}</h2>
            <button type="button" class="template-button" :disabled="downloading" @click="downloadCopy">
              {{ $t('templates.download') }}
            </button>
          </header>
          <p v-if="downloadPath" class="template-success" role="status">{{ $t('templates.downloaded', { path: downloadPath }) }}</p>
          <div v-if="previewMode === 'native'" class="native-preview">
            <img :key="page" :src="url(selected.id, 'pages/' + page)" :alt="$t('templates.preview') + ' ' + page"
              @error="previewMode = 'snapshot'" />
            <nav>
              <button type="button" class="template-button" :disabled="page === 1" :aria-label="$t('templates.previous')" @click="page--">←</button>
              <span>{{ page }} / {{ selected.previewPages }}</span>
              <button type="button" class="template-button" :disabled="page === selected.previewPages" :aria-label="$t('templates.next')" @click="page++">→</button>
            </nav>
          </div>
          <TemplatePreview v-else :url="url(selected.id, 'snapshot')" />
          <footer>
            <span class="template-original">{{ selected.originalName }}</span>
            <button v-if="nativeOpen && (!docxOnly || selected.format === 'docx')" type="button" class="template-button"
              :disabled="creating" @click="createCopy">{{ $t(creating ? 'templates.creating' : 'templates.create') }}</button>
          </footer>
          <p v-if="created" class="template-success" role="status">{{ $t('templates.created') }}</p>
        </section>
        <section class="template-panel template-instructions">
          <header>
            <h2>{{ $t('templates.instructions') }}</h2>
            <button v-if="!editing" type="button" class="template-button template-edit" @click="edit">{{ $t('templates.edit') }}</button>
          </header>
          <form v-if="editing" @submit.prevent="save">
            <textarea ref="editor" v-model="draft" :readonly="saving" maxlength="50000" rows="13" :aria-label="$t('templates.instructions')" />
            <div>
              <p v-if="saveError" ref="saveError" class="template-error" role="alert">{{ saveError }}</p>
              <div class="template-actions">
                <button type="button" class="template-button" :disabled="saving" @click="editing = false">{{ $t('templates.cancel') }}</button>
                <button class="template-button template-primary" :disabled="saving || !draft.trim()">{{ $t('templates.save') }}</button>
              </div>
            </div>
          </form>
          <div v-else class="template-markdown" v-html="instructionsHtml"></div>
          <p v-if="saved" class="template-success" role="status">{{ $t('templates.saved') }}</p>
        </section>
      </div>

      <div v-else-if="entries.length" class="template-grid">
        <button
          v-for="entry in entries"
          :key="entry.id"
          type="button"
          class="template-card setting-section"
          @click="openDetails(entry.id)"
        >
          <TemplateCover :entry="entry" :thumbnail="coverUrl(entry)" />
          <span class="template-card-name">{{ entry.name }}</span>
        </button>
      </div>

      <div v-else-if="!error" class="template-empty">
        <h2>{{ $t('templates.emptyTitle') }}</h2>
        <p>{{ $t('templates.emptyHint') }}</p>
        <blockquote>{{ $t('templates.example') }}</blockquote>
      </div>
    </section>
  </main>
</template>

<script>
import MarkdownIt from 'markdown-it';
import { downloadTemplateFile, templateEndpoint, templateRequest } from '../js/documentTemplates.mjs';
import TemplatePreview from './TemplatePreview.vue';
import TemplateCover from './TemplateCover.vue';

const markdown = new MarkdownIt({ html: false }).disable(['image', 'link', 'autolink']);

export default {
  components: { TemplateCover, TemplatePreview },
  props: {
    baseUrl: { type: String, required: true },
    createDocument: { type: Function, required: true },
    downloadDocument: { type: Function, default: downloadTemplateFile },
    nativeOpen: { type: Boolean, default: true },
    docxOnly: { type: Boolean, default: false }
  },
  data: () => ({
    entries: [], selected: null, page: 1, previewMode: '', error: '', loading: true,
    creating: false, created: false, downloading: false, downloadPath: '',
    editing: false, saving: false, saved: false, saveError: '', draft: ''
  }),
  computed: {
    instructionsHtml() {
      return this.selected ? markdown.render(this.selected.instructions) : '';
    }
  },
  mounted() {
    this.loadTemplates();
  },
  methods: {
    url(id, action) {
      return templateEndpoint(this.baseUrl, id, action);
    },
    coverUrl(entry) {
      if (entry.previewPages) return this.url(entry.id, 'pages/1');
      return entry.hasThumbnail ? this.url(entry.id, 'cover') : '';
    },
    async fetchJson(id) {
      this.loading = true;
      this.error = '';
      try {
        const response = await templateRequest(this.url(id));
        return await response.json();
      } catch (error) {
        this.error = this.$t('templates.loadFailed', { error: error.message });
        return null;
      } finally {
        this.loading = false;
      }
    },
    async loadTemplates() {
      const entries = await this.fetchJson();
      if (entries) this.entries = entries;
    },
    async openDetails(id) {
      this.created = false;
      this.downloadPath = '';
      this.editing = this.saved = false;
      this.page = 1;
      this.selected = await this.fetchJson(id);
      if (!this.selected) return;
      this.previewMode = this.selected.previewPages ? 'native' : 'snapshot';
      await this.$nextTick();
      this.$refs.body.scrollTop = 0;
      this.$refs.heading.focus();
    },
    closeDetails() {
      if (this.editing && this.draft !== this.selected.instructions && !window.confirm(this.$t('templates.discard'))) return;
      this.selected = null;
      this.error = '';
    },
    async edit() {
      this.draft = this.selected.instructions;
      this.saved = false;
      this.saveError = '';
      this.editing = true;
      await this.$nextTick();
      this.$refs.editor.focus();
    },
    async save() {
      if (this.saving) return;
      this.saving = true;
      this.saveError = '';
      try {
        const res = await templateRequest(this.url(this.selected.id, 'instructions'), {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ instructions: this.draft, previous: this.selected.instructions })
        });
        this.selected = await res.json();
        this.editing = false;
        this.saved = true;
      } catch (err) {
        this.saveError = err.message;
        await this.$nextTick();
        this.$refs.saveError?.scrollIntoView({ block: 'nearest' });
      } finally {
        this.saving = false;
      }
    },
    async downloadCopy() {
      if (this.downloading) return;
      const { id, originalName, name, format } = this.selected;
      this.downloading = true;
      this.downloadPath = this.error = '';
      try {
        const path = await this.downloadDocument(this.url(id, 'file'), originalName || `${name}.${format}`, this.$t('templates.download'));
        if (this.selected?.id === id) this.downloadPath = path || '';
      } catch (error) {
        if (this.selected?.id === id) this.error = this.$t('templates.downloadFailed', { error: error.message });
      } finally {
        this.downloading = false;
      }
    },
    async createCopy() {
      this.error = '';
      this.created = false;
      this.creating = true;
      const id = this.selected.id;
      try {
        await this.createDocument(id);
        if (this.selected?.id === id) this.created = true;
      } catch (error) {
        if (this.selected?.id === id) this.error = this.$t('templates.createFailed', { error: error.message });
      } finally {
        this.creating = false;
      }
    }
  }
};
</script>

<style scoped src="../assets/setting.css"></style>
<style scoped>
.templates-pane {
  --template-gutter: clamp(16px, 4vw, 32px);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  height: var(--ui-viewport-height, 100vh);
  overflow: hidden;
  background: var(--ui-panel, #fff);
  color: var(--ui-text, #25273b);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}
.templates-header {
  align-items: center;
  justify-content: space-between;
  margin: 0 var(--template-gutter);
  padding-top: 24px;
}
.templates-header h1 {
  overflow-wrap: anywhere;
  margin: 0;
  color: var(--ui-text, #333);
  font-size: 20px;
  line-height: 1.25;
  font-weight: 600;
}
.templates-body {
  flex: 1;
  overflow: auto;
  padding: 24px var(--template-gutter);
}
.template-button,
.template-back,
.template-card {
  font: inherit;
  cursor: pointer;
}
.template-button {
  box-sizing: border-box;
  display: inline-block;
  padding: 6px 13px;
  flex-shrink: 0;
  border: 1px solid var(--ui-line, #dde0ec);
  border-radius: 7px;
  background: var(--ui-panel, #fff);
  color: var(--ui-text, #494e70);
  text-decoration: none;
  text-align: center;
}
.template-button:hover,
.template-back:hover {
  background: var(--ui-hover, #f0efff);
}
.template-button:disabled {
  opacity: .6;
  cursor: default;
}
.template-primary {
  background: #5b50c8;
  border-color: #5b50c8;
  color: #fff;
}
.template-primary:hover {
  background: #4d43b1;
}
.template-edit {
  color: #fff;
  background: #2563eb;
  border-color: #2563eb;
}
.template-edit:hover {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.template-back {
  display: block;
  margin: 0 0 7px -5px;
  padding: 2px 5px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ui-accent, #534cae);
}
.template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(145px, 1fr));
  gap: 18px;
}
.template-card {
  display: flex;
  flex-direction: column;
  align-self: start;
  align-items: stretch;
  min-width: 0;
  margin: 0;
  padding: 0;
  overflow: hidden;
  text-align: left;
  color: var(--ui-text, #333);
  border: 0;
}
.template-card:hover {
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
}
.template-card:focus-visible {
  outline: 2px solid #667eea;
  outline-offset: 2px;
}
.template-card-name {
  display: block;
  padding: 11px 12px;
  overflow-wrap: anywhere;
  border-top: 1px solid var(--ui-line, #f0f0f0);
  font-weight: 600;
}
.template-detail {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  align-items: start;
  gap: 22px;
}
.template-original {
  margin: 4px 0;
  color: var(--ui-secondary, #59617b);
  overflow-wrap: anywhere;
}
.template-panel {
  min-width: 0;
  border: 1px solid var(--ui-line, #e0e3ed);
  border-radius: 10px;
  background: var(--ui-panel, #fff);
}
.template-panel header, .template-panel footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--ui-line, #e5e8f0);
}
.template-panel h2,
.template-empty h2 {
  margin: 0;
  font-size: 17px;
}
.template-markdown {
  overflow: auto;
  padding: 15px 16px;
  overflow-wrap: anywhere;
  font-size: 14px;
  line-height: 1.65;
}
.template-markdown :deep(h1),
.template-markdown :deep(h2),
.template-markdown :deep(h3) {
  margin: 14px 0 6px;
  font-size: 16px;
}
.template-markdown :deep(p),
.template-markdown :deep(ol),
.template-markdown :deep(ul) {
  margin: 0 0 10px;
}
.template-markdown :deep(ol),
.template-markdown :deep(ul) {
  padding-left: 21px;
}
.template-markdown :deep(pre) {
  white-space: pre-wrap;
}
.template-markdown :deep(:first-child) {
  margin-top: 0;
}
.template-error,
.template-success {
  margin: 0 0 14px;
  padding: 9px 12px;
  border-radius: 7px;
  overflow-wrap: anywhere;
}
.template-error {
  color: var(--ui-danger, #a12839);
  background: var(--ui-danger-bg, #fff0f1);
}
.template-success {
  margin: 12px 16px 0;
  color: var(--ui-success, #287250);
  background: var(--ui-success-bg, #eff9f3);
}
.template-state,
.template-empty {
  margin: 8vh auto 0;
  text-align: center;
  color: var(--ui-secondary, #535b76);
}
.template-empty {
  max-width: 430px;
  padding: 26px;
  border: 1px dashed var(--ui-line, #c8cce2);
  border-radius: 12px;
  background: var(--ui-panel, #fff);
}
.template-empty blockquote {
  margin: 16px 0 0;
  padding: 10px 12px;
  border-radius: 7px;
  background: var(--ui-hover, #f1effd);
  color: var(--ui-accent, #443b8d);
}
@media (max-width: 690px) {
  .template-detail { grid-template-columns: 1fr; }
  .template-markdown { max-height: 60vh; }
}
.template-panel { overflow:hidden; }
.template-panel form { display:grid; gap:10px; padding:14px 16px; justify-items:start; }
.template-panel textarea { box-sizing:border-box; width:100%; resize:vertical; padding:10px; border:1px solid var(--ui-line, #cbd0df); border-radius:6px; font:inherit; color:inherit; }
.template-instructions textarea { font:13px/1.65 ui-monospace, monospace; }
.template-actions { display:flex; gap:6px; }
@media (min-width: 691px) {
  .template-detail {
    min-height: 100%;
    align-items: stretch;
  }
  .template-instructions {
    /* The preview sets the row height, even when the prompt is very long. */
    contain: size;
    display: flex;
    flex-direction: column;
  }
  .template-markdown,
  .template-instructions form {
    flex: 1;
    min-height: 0;
  }
  .template-instructions form { grid-template-rows: minmax(0, 1fr) auto; }
  .template-instructions textarea { min-height: 0; resize: none; }
}
.template-panel footer { border-top:1px solid var(--ui-line, #e5e8f0); border-bottom:0; }
.template-original { font-size:12px; }
.native-preview { background:var(--ui-hover, #edf0f5); padding:12px; text-align:center; }
.native-preview img { display:block; max-width:100%; height:clamp(340px,56vh,820px); object-fit:contain; margin:auto; }
.native-preview nav { display:flex; gap:14px; align-items:center; justify-content:center; margin-top:10px; }
</style>
