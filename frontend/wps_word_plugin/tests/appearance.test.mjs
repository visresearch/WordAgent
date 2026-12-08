import assert from 'node:assert/strict';
import test from 'node:test';
import { installAppearance, getAppearanceSnapshot, setAppearanceMode } from '../../shared/js/appearance.mjs';

function mockAppearance(t, systemDark = false) {
  const storage = new Map();
  const dataset = {};
  const ribbonChanges = [];
  const media = {
    matches: systemDark,
    addListener(callback) { this.listener = callback; },
    removeListener() {},
    change(matches) { this.matches = matches; this.listener(); }
  };
  globalThis.window = Object.assign(new EventTarget(), {
    matchMedia: () => media,
    setInterval: () => 1,
    clearInterval() {},
    localStorage: {
      getItem: key => storage.get(key),
      setItem: (key, value) => storage.set(key, value)
    }
  });
  globalThis.document = Object.assign(new EventTarget(), { documentElement: { dataset } });
  let dispose = () => {};
  t.after(() => { dispose(); delete globalThis.document; delete globalThis.window; });
  return {
    dataset, media, ribbonChanges, storage,
    install(readHost) {
      dispose();
      dispose = installAppearance('wps', {
        readHost, onRibbonChange: theme => ribbonChanges.push(theme), ribbonPage: true
      });
    }
  };
}

test('WPS ribbon colors follow the native skin independently of the task pane preference', async t => {
  const host = mockAppearance(t, true);
  let native = 'light';
  host.install(() => native);
  await Promise.resolve();
  assert.equal(host.dataset.ribbonTheme, 'light');
  assert.equal(host.dataset.addinTheme, 'light');

  setAppearanceMode('dark');
  assert.equal(host.dataset.addinTheme, 'dark');
  assert.equal(host.dataset.ribbonTheme, 'light');
  host.media.change(false);
  assert.equal(host.dataset.ribbonTheme, 'light');
  assert.deepEqual(host.ribbonChanges, ['neutral', 'light']);

  native = 'dark';
  window.dispatchEvent(new Event('focus'));
  await Promise.resolve();
  setAppearanceMode('light');
  assert.equal(host.dataset.addinTheme, 'light');
  assert.equal(host.dataset.ribbonTheme, 'dark');
  assert.deepEqual(host.ribbonChanges, ['neutral', 'light', 'dark']);

  host.install(() => native);
  assert.equal(host.dataset.addinTheme, 'light');
  assert.equal(host.dataset.ribbonTheme, 'dark');
});

test('unknown native skin uses a neutral icon even when Windows and the task pane are dark', async t => {
  const host = mockAppearance(t, true);
  let native = 'light';
  host.install(() => native);
  await Promise.resolve();
  native = null;
  window.dispatchEvent(new Event('focus'));
  await Promise.resolve();
  assert.equal(host.dataset.addinTheme, 'dark');
  assert.equal(host.dataset.ribbonTheme, 'neutral');
  assert.equal(host.storage.get('wence-addin-appearance:wps:host'), '');
  setAppearanceMode('dark');
  host.media.change(false);
  assert.equal(host.dataset.addinTheme, 'dark');
  assert.equal(host.dataset.ribbonTheme, 'neutral');
});

test('WPS explicitly following the OS updates the native icons on system theme changes', async t => {
  const host = mockAppearance(t, true);
  host.install(() => 'system');
  await Promise.resolve();
  assert.equal(host.dataset.ribbonTheme, 'dark');
  assert.equal(getAppearanceSnapshot().hostScheme, 'dark');
  setAppearanceMode('dark');
  host.media.change(false);
  assert.equal(host.dataset.ribbonTheme, 'light');
  assert.equal(host.dataset.addinTheme, 'dark');
  assert.equal(getAppearanceSnapshot().hostScheme, 'light');
  host.install(() => 'system');
  assert.equal(host.dataset.ribbonTheme, 'light', 'explicit system preference survives reload');
});
