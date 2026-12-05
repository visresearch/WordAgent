<template>
  <div class="viewer">
    <p v-if="error" class="notice" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="notice" role="status">{{ $t('common.loading') }}</p>
    <iframe ref="frame" sandbox="allow-same-origin" :title="$t('templates.preview')" :srcdoc="shell" @load="render" />
  </div>
</template>

<script>
import { templateRequest } from '../js/documentTemplates.mjs';

const shell = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data: blob:; base-uri 'none'; form-action 'none'">
<style>html{background:#edf0f5}body{margin:0}#pages .docx-wrapper{background:transparent;padding:12px}
#pages .docx-wrapper>section.docx{box-shadow:0 1px 5px #19244025;margin-bottom:16px}
.plain{margin:12px;padding:22px;background:white;font:15px/1.7 sans-serif;white-space:pre-wrap}</style>
</head><body><div id="pages"></div></body></html>`;

export default {
  props: { url: { type: String, required: true }, format: { type: String, required: true } },
  data: () => ({ shell, loading: true, error: '' }),
  beforeUnmount() { this.resize?.disconnect(); this.controller?.abort(); },
  methods: {
    async render() {
      const frame = this.$refs.frame;
      const doc = frame.contentDocument;
      const pages = doc?.getElementById('pages');
      if (!pages) return;
      this.controller = new AbortController();
      try {
        const res = await templateRequest(this.url, { signal: this.controller.signal });
        if (this.format === 'docx') {
          const { renderAsync } = await import('docx-preview');
          const styleHost = doc.createElement('div');
          doc.head.appendChild(styleHost);
          await renderAsync(await res.blob(), pages, styleHost, {
            useBase64URL: true, renderAltChunks: false, renderComments: false,
          });
          const fit = () => {
            const sheet = pages.querySelector('section.docx');
            if (sheet?.offsetWidth) pages.style.zoom = Math.min(1, (frame.clientWidth - 16) / (sheet.offsetWidth + 24));
          };
          fit();
          this.resize = new ResizeObserver(fit);
          this.resize.observe(frame);
          doc.addEventListener('click', e => { if (e.target.closest('a')) e.preventDefault(); });
        } else {
          const snapshot = await res.json();
          const text = p => (p.runs || []).map(r => r.text || '').join('');
          pages.className = 'plain';
          pages.textContent = snapshot.paragraphs.map(p => p.tables
            ? p.tables.flatMap(t => t.cells.map(row => row.map(cell => cell.paragraphs.map(text).join(' ')).join('  '))).join('\n')
            : text(p)).join('\n');
        }
      } catch (err) {
        if (err.name !== 'AbortError') this.error = this.$t('templates.loadFailed', { error: err.message });
      } finally {
        this.loading = false;
      }
    }
  }
};
</script>

<style scoped>
.viewer { position:relative; background:#edf0f5; }
iframe { display:block; box-sizing:border-box; width:100%; height:clamp(380px,66vh,900px); border:0; }
.notice { position:absolute; inset:0 0 auto; margin:0; padding:10px; background:white; }
</style>
