// Each host has its own preference. Task panes and dialogs share updates on the same origin.
const modes = ['host', 'light', 'dark'];
const prefix = 'wence-addin-appearance:';
export const appearanceChanged = 'wence-appearance-changed';
let current;

const validScheme = value => value === 'light' || value === 'dark' ? value : null;
const validHostPreference = value => value === 'system' ? value : validScheme(value);

export function readOfficeScheme(office) {
  try {
    const theme = office?.context?.officeTheme;
    if (typeof theme?.isDarkTheme === 'boolean') return theme.isDarkTheme ? 'dark' : 'light';
    const hex = theme?.bodyBackgroundColor?.match(/^#?([0-9a-f]{6})$/i)?.[1];
    if (hex) {
      const [r, g, b] = hex.match(/../g).map(pair => parseInt(pair, 16));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128 ? 'dark' : 'light';
    }
  } catch { /* Some Office dialogs expose only the dialog APIs. */ }
  return null;
}

export function getAppearanceMode() {
  return current?.mode ?? 'host';
}

export function getAppearanceSnapshot() {
  return current?.snapshot();
}

// Office dialogs can have storage isolated from their parent task pane.
export function receiveAppearance(snapshot) {
  if (modes.includes(snapshot?.mode) && validScheme(snapshot.hostScheme)) current?.receive(snapshot);
}

export function setAppearanceMode(mode) {
  if (modes.includes(mode)) current?.select(mode);
}

export function installAppearance(host, { readHost, onRibbonChange, onSelect, initialMode, initialScheme, ribbonPage = false } = {}) {
  const key = prefix + host;
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const stored = (name) => {
    try { return window.localStorage.getItem(name); } catch { return null; }
  };
  const persist = (name, value) => {
    try { window.localStorage.setItem(name, value); } catch { /* Storage can be partitioned. */ }
  };
  const saved = initialMode ?? stored(key);
  let mode = modes.includes(saved) ? saved : 'host';
  let native = validHostPreference(initialScheme ?? stored(key + ':host'));
  let disposed = false;
  let pending = false;
  const resolvedHostScheme = () => validScheme(native) ?? (media.matches ? 'dark' : 'light');
  const apply = () => {
    const hostScheme = resolvedHostScheme();
    const scheme = mode === 'host' ? hostScheme : mode;
    const changed = root.dataset.addinTheme !== scheme || root.dataset.appearanceMode !== mode;
    root.dataset.addinTheme = scheme;
    root.dataset.appearanceMode = mode;
    if (onRibbonChange) {
      // The native ribbon and the add-in's webview can have different backgrounds.
      // Only use the system theme for native icons when the host explicitly follows it.
      const ribbon = native === 'system' ? hostScheme : (validScheme(native) ?? 'neutral');
      if (root.dataset.ribbonTheme !== ribbon) {
        root.dataset.ribbonTheme = ribbon;
        onRibbonChange(ribbon);
      }
    }
    if (changed) window.dispatchEvent(new CustomEvent(appearanceChanged));
  };
  const refresh = async () => {
    if (pending || disposed || (!onRibbonChange && mode !== 'host') || !readHost) return;
    pending = true;
    try {
      const next = await readHost();
      // undefined means the host is unavailable (e.g. an Office dialog).
      // null means the native theme is unknown; 'system' means it follows the OS.
      if (!disposed && next !== undefined && validHostPreference(next) !== native) {
        native = validHostPreference(next);
        persist(key + ':host', native ?? '');
        apply();
      }
    } catch { /* Keep the last host color while the desktop service is offline. */ }
    finally { pending = false; }
  };
  const select = (next) => {
    mode = next;
    persist(key, mode);
    apply();
    onSelect?.(mode);
    if (mode === 'host') void refresh();
  };
  const storageChanged = (e) => {
    if (e.key === key || e.key === null) {
      mode = modes.includes(e.newValue) ? e.newValue : 'host';
      apply();
      void refresh();
    } else if (e.key === key + ':host') {
      native = validHostPreference(e.newValue);
      apply();
    }
  };
  const visible = () => { if (!document.hidden || ribbonPage) void refresh(); };
  current = {
    get mode() { return mode; },
    select,
    snapshot: () => ({ mode, hostScheme: resolvedHostScheme() }),
    receive(snapshot) {
      mode = snapshot.mode;
      native = snapshot.hostScheme;
      persist(key, mode);
      apply();
    }
  };
  apply();
  void refresh();
  media.addListener(apply);
  window.addEventListener('storage', storageChanged);
  window.addEventListener('focus', refresh);
  document.addEventListener('visibilitychange', visible);
  // Word does not expose a portable theme-change event. WPS also changes skin while a pane is open.
  const timer = window.setInterval(visible, 4000);
  return () => {
    disposed = true;
    window.clearInterval(timer);
    media.removeListener(apply);
    window.removeEventListener('storage', storageChanged);
    window.removeEventListener('focus', refresh);
    document.removeEventListener('visibilitychange', visible);
    current = null;
  };
}
