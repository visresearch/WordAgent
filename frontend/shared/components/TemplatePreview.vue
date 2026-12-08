<template>
  <div class="viewer" :class="{ 'cover-viewer': cover }">
    <p v-if="error" class="notice" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="notice" role="status">{{ $t('common.loading') }}</p>
    <iframe ref="frame" sandbox="allow-same-origin" :title="$t('templates.preview')" :srcdoc="shell"
      :tabindex="cover ? -1 : null" :loading="cover ? 'lazy' : 'eager'" @load="render" />
  </div>
</template>

<script>
import { templateRequest } from '../js/documentTemplates.mjs';

const shell = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data: blob:; base-uri 'none'; form-action 'none'">
<style>html{color-scheme:light;background:#edf0f5;color:#181818}body{margin:0}#pages .docx-wrapper{background:transparent;padding:12px}
#pages .docx-wrapper>section.docx{box-shadow:0 1px 5px #19244025;margin-bottom:16px}
html.cover,html.cover body{background:white;overflow:hidden}
html.cover section.docx{width:210mm;min-height:297mm}
.plain{margin:12px;padding:22px;background:white;font:15px/1.7 sans-serif;white-space:pre-wrap}</style>
</head><body><div id="pages"></div></body></html>`;

function keepCoverSections(body) {
  // Section properties sit at the end of a section. The incoming section's type
  // determines whether its content continues on the cover or starts a new page.
  let previousEnd = -1;
  for (let index = 0; index <= body.children.length; index++) {
    const section = index === body.children.length ? body.props : body.children[index].sectionProps;
    if (!section) continue;
    if (previousEnd >= 0 && section.type !== 'continuous' && section.type !== 'nextColumn') {
      body.children.length = previousEnd + 1;
      const last = body.children[previousEnd];
      body.props = last.sectionProps;
      delete last.sectionProps;
      break;
    }
    previousEnd = index;
  }
}

export default {
  props: { url: { type: String, required: true }, format: { type: String, required: true }, cover: Boolean },
  emits: ['page-size'],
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
        doc.documentElement.classList.toggle('cover', this.cover);
        const res = await templateRequest(this.url, { signal: this.controller.signal });
        if (this.format === 'docx') {
          const { parseAsync, renderDocument } = await import('docx-preview');
          const options = {
            useBase64URL: true, renderAltChunks: false, renderComments: false,
            inWrapper: !this.cover, ignoreLastRenderedPageBreak: !this.cover,
          };
          const document = await parseAsync(await res.blob(), options);
          if (this.cover) keepCoverSections(document.documentPart.body);
          const nodes = await renderDocument(document, options);
          if (this.controller.signal.aborted) return;
          for (const node of nodes) {
            if (node.nodeName === 'STYLE') doc.head.appendChild(node);
            else if (!this.cover || !pages.childElementCount) pages.appendChild(node);
          }
          const sheet = pages.querySelector('section.docx');
          if (this.cover && sheet) {
            // A section can span several physical pages when Word omitted saved page breaks.
            sheet.style.height = sheet.style.minHeight || '297mm';
          }
          const fit = () => {
            if (!sheet?.offsetWidth || !frame.clientWidth) return;
            if (this.cover) this.$emit('page-size', sheet.offsetWidth, sheet.offsetHeight);
            pages.style.zoom = this.cover ? frame.clientWidth / sheet.offsetWidth
              : Math.min(1, (frame.clientWidth - 16) / (sheet.offsetWidth + 24));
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
.viewer { position:relative; background:var(--ui-hover, #edf0f5); }
iframe { display:block; box-sizing:border-box; width:100%; height:clamp(380px,66vh,900px); border:0; }
.cover-viewer { position:absolute; inset:0; pointer-events:none; }
.cover-viewer iframe { height:100%; }
.notice { position:absolute; inset:0 0 auto; margin:0; padding:10px; background:var(--ui-panel, white); }
</style>
