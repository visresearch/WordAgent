import { readFileSync } from 'node:fs';
import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { copyFile } from 'wpsjs/vite_plugins';

// WPS requests these fixed URLs directly from the native ribbon.
const ribbonIcons = ['robot', 'session', 'template', 'setting', 'about', 'debug', 'newFromTemp'];
const ribbonAssets = new Map();
for (const name of ribbonIcons) {
  const source = new URL(`../shared/assets/icons/${name}.svg`, import.meta.url);
  for (const scheme of ['light', 'dark', 'neutral']) {
    ribbonAssets.set(`/images/ribbon/${scheme}/${name}.svg`, source);
  }
}

function ribbonImage(url, source) {
  const svg = readFileSync(source, 'utf8');
  if (url.startsWith('/images/ribbon/light/')) return svg;
  // Use solid fills without adding outlines, which distort small native icons.
  // Neutral gray remains readable on both light and dark ribbons when the skin is unknown.
  const color = url.startsWith('/images/ribbon/dark/') ? '#edf1f7' : '#767676';
  return svg.replace('<svg ', `<svg fill="${color}" `)
    .replace(/fill="#(?:[0-9a-f]{3}|[0-9a-f]{6})"/gi, `fill="${color}"`);
}

export default defineConfig({
  base: './',
  build: {
    assetsInlineLimit: 0
  },
  plugins: [
    copyFile({ src: 'manifest.xml', dest: 'manifest.xml' }),
    {
      name: 'wps-ribbon-icons',
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          const url = req.url.split('?')[0];
          const source = ribbonAssets.get(url);
          if (!source) return next();
          res.setHeader('Content-Type', 'image/svg+xml');
          res.end(ribbonImage(url, source));
        });
      },
      generateBundle(_options, bundle) {
        for (const [url, source] of ribbonAssets) {
          this.addWatchFile(fileURLToPath(source));
          const fileName = url.slice(1);
          if (!bundle[fileName]) this.emitFile({ type: 'asset', fileName, source: ribbonImage(url, source) });
        }
      }
    },
    vue()
  ],
  resolve: {
    dedupe: ['markdown-it', 'docx-preview'],
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
  },
  server: { host: '0.0.0.0' }
});
