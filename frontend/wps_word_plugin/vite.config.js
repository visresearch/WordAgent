import { readFileSync } from 'node:fs';
import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { copyFile } from 'wpsjs/vite_plugins';

// WPS requests these fixed URLs directly from the native ribbon.
const ribbonIcons = ['robot', 'session', 'template', 'setting', 'about', 'debug', 'newFromTemp'];
const ribbonAssets = new Map(ribbonIcons.map((name) => [
  `/images/${name}.svg`,
  new URL(`../shared/assets/icons/${name}.svg`, import.meta.url)
]));

export default defineConfig({
  base: './',
  build: {
    assetsInlineLimit: 0,
    rollupOptions: {
      output: {
        assetFileNames(asset) {
          return ribbonAssets.has(`/images/${asset.name}`)
            ? 'images/[name][extname]'
            : 'assets/[name]-[hash][extname]';
        }
      }
    }
  },
  plugins: [
    copyFile({ src: 'manifest.xml', dest: 'manifest.xml' }),
    {
      name: 'wps-ribbon-icons',
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          const source = ribbonAssets.get(req.url.split('?')[0]);
          if (!source) return next();
          res.setHeader('Content-Type', 'image/svg+xml');
          res.end(readFileSync(source));
        });
      },
      generateBundle(_options, bundle) {
        for (const [url, source] of ribbonAssets) {
          this.addWatchFile(fileURLToPath(source));
          const fileName = url.slice(1);
          if (!bundle[fileName]) this.emitFile({ type: 'asset', fileName, source: readFileSync(source) });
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
