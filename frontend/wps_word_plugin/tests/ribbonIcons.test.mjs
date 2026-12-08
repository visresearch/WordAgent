import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { loadConfigFromFile } from 'vite';

test('native ribbon SVGs keep their original shapes and use the same solid colors in dev and build', async () => {
  const configFile = fileURLToPath(new URL('../vite.config.js', import.meta.url));
  const { config } = await loadConfigFromFile({ command: 'build', mode: 'production' }, configFile);
  const plugin = config.plugins.find(plugin => plugin.name === 'wps-ribbon-icons');
  const assets = new Map();
  plugin.generateBundle.call({
    addWatchFile() {},
    emitFile(asset) { assets.set(asset.fileName, asset.source); }
  }, {}, {});
  let middleware;
  plugin.configureServer({ middlewares: { use(fn) { middleware = fn; } } });

  const icons = ['robot', 'session', 'template', 'setting', 'about', 'debug', 'newFromTemp'];
  const schemes = { light: null, dark: '#edf1f7', neutral: '#767676' };
  assert.equal(assets.size, icons.length * Object.keys(schemes).length);
  for (const name of icons) {
    const original = readFileSync(new URL(`../../shared/assets/icons/${name}.svg`, import.meta.url), 'utf8');
    for (const [scheme, color] of Object.entries(schemes)) {
      const path = `images/ribbon/${scheme}/${name}.svg`;
      const svg = assets.get(path);
      assert.ok(svg, path);
      if (!color) assert.equal(svg, original);
      else {
        assert.match(svg, new RegExp(`<svg fill="${color}" `));
        assert.ok([...svg.matchAll(/fill="(#[0-9a-f]+)"/gi)].every(([, fill]) => fill === color));
        // Changing the fill must not introduce a keyline or alter the icon geometry.
        assert.equal(svg.replace(/ fill="[^"]*"/g, ''), original.replace(/ fill="[^"]*"/g, ''));
      }
      let served;
      middleware({ url: `/${path}?cache=1` }, {
        setHeader(name, value) { assert.equal(value, 'image/svg+xml'); },
        end(body) { served = body; }
      }, () => assert.fail(`Missing dev asset: ${path}`));
      assert.equal(served, svg);
    }
  }
});
