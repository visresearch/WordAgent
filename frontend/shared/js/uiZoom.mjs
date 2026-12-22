const MIN_ZOOM = 0.75;
const MAX_ZOOM = 2;
const ZOOM_STEP = 0.25;
const DEFAULT_CHAT_ZOOM = 1.25;

export const UI_ZOOM_EVENT = 'ui-zoom-change';
export const INITIAL_CHAT_ZOOM_EVENT = 'initial-chat-zoom-change';
export const CHAT_ZOOM_OPTIONS = Object.freeze([1, 1.25, 1.5]);

let zoom = 1;
let current;

function getZoomContext(host) {
  const { hash = '', search = '', pathname = '' } = window.location || {};
  const route = hash.replace(/^#/, '');
  const queryIndex = route.indexOf('?');
  const params = new URLSearchParams(queryIndex >= 0 ? route.slice(queryIndex + 1) : search);
  const windowId = params.get('windowId');
  const routePath = route.split('?')[0];
  const panel = (routePath || pathname).split('/').filter(Boolean).pop();
  // The WPS browser entry redirects to /aichat after zoom is installed.
  // In native WPS the same URL also hosts the hidden ribbon page.
  const browserChat = host === 'wps' && !window.Application && !window.wps
    && (!routePath || routePath === '/') && (pathname.endsWith('/') || pathname.endsWith('/index.html'));
  const isChat = browserChat || panel === 'aichat' || (host === 'word' && pathname.endsWith('/taskpane.html'));
  // Only manual changes belong to a specific window.
  const storageKey = windowId && panel ? `wence_${host}_ui_zoom:${windowId}:${panel}` : null;
  return { storageKey, isChat };
}

function readZoom(key) {
  try {
    return key ? window.localStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

function saveZoom(key, value) {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    // Embedded browsers can restrict storage. Keep the in-memory selection.
  }
}

export function getInitialChatZoom() {
  return current?.initialChatZoom;
}

export function setInitialChatZoom(value) {
  if (CHAT_ZOOM_OPTIONS.includes(value)) current?.select(value);
}

function normalizeZoom(value, defaultZoom) {
  const number = Number(value);
  // Keep legacy 10-point preferences and allow exact 25-point changes from them.
  return Number.isFinite(number) && number > 0
    ? Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Math.round(number * 100) / 100))
    : defaultZoom;
}

export function getUiZoom() {
  return zoom;
}

export function getUiViewport() {
  return { width: window.innerWidth / zoom, height: window.innerHeight / zoom };
}

// Chromium < 128 returns rectangles before root CSS zoom; newer CEF versions
// include that zoom. Measure the root to use layout coordinates on both.
export function getUiRect(element) {
  const rect = element.getBoundingClientRect();
  const scale = document.documentElement.getBoundingClientRect().width / getUiViewport().width || 1;
  return Object.fromEntries(
    ['left', 'top', 'right', 'bottom', 'width', 'height'].map(key => [key, rect[key] / scale])
  );
}

export function installUiZoom(host = 'wps', { initialChatZoom, onSelect } = {}) {
  const { storageKey, isChat } = getZoomContext(host);
  const preferenceKey = `wence_${host}_initial_chat_zoom`;
  const saved = Number(initialChatZoom ?? readZoom(preferenceKey));
  let preference = CHAT_ZOOM_OPTIONS.includes(saved) ? saved : null;
  const root = document.documentElement;
  const previousZoom = root.style.zoom;
  const viewportProperties = ['--ui-viewport-width', '--ui-viewport-height'];
  const previousViewport = viewportProperties.map(name => root.style.getPropertyValue(name));

  const updateViewport = () => {
    const { width, height } = getUiViewport();
    // CSS viewport units are not reduced by CSS zoom. Compensate explicitly so
    // the chat input and dialog footers stay inside the native pane at any DPI.
    root.style.setProperty(viewportProperties[0], `${width}px`);
    root.style.setProperty(viewportProperties[1], `${height}px`);
  };

  const applyZoom = (value, persist = false) => {
    const next = normalizeZoom(value, isChat ? DEFAULT_CHAT_ZOOM : 1);
    const changed = next !== zoom;
    zoom = next;
    root.style.zoom = String(zoom);
    updateViewport();
    if (persist && storageKey && !(isChat && preference)) {
      saveZoom(storageKey, zoom);
    }
    if (changed) {
      window.dispatchEvent(new Event(UI_ZOOM_EVENT));
    }
  };

  const onWheel = event => {
    if (!event.ctrlKey || event.altKey || event.metaKey || event.shiftKey
      || !Number.isFinite(event.deltaY) || event.deltaY === 0) {
      return;
    }
    // Prevent native browser zoom too, including when already at the limit.
    event.preventDefault();
    // CEF wheel delta units vary by platform. Use only the direction for one step.
    applyZoom(zoom + (event.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP), true);
  };

  const onKeydown = event => {
    if (!event.ctrlKey || event.altKey || event.metaKey) return;
    let next;
    if (event.key === '+' || event.key === '=' || event.code === 'NumpadAdd') {
      next = zoom + ZOOM_STEP;
    } else if (event.key === '-' || event.code === 'NumpadSubtract') {
      next = zoom - ZOOM_STEP;
    } else if (event.key === '0' && !event.shiftKey) {
      next = 1;
    } else {
      return;
    }
    event.preventDefault();
    applyZoom(next, true);
  };

  // Preserve existing per-window zoom until the user explicitly picks a
  // starting zoom. After that, shortcuts only adjust the current chat pane.
  applyZoom(isChat && preference ? preference : readZoom(storageKey));

  const applyPreference = value => {
    preference = value;
    if (isChat) applyZoom(value);
    window.dispatchEvent(new Event(INITIAL_CHAT_ZOOM_EVENT));
  };
  const onStorage = event => {
    if (event.key !== preferenceKey) return;
    const value = Number(event.newValue);
    if (CHAT_ZOOM_OPTIONS.includes(value)) applyPreference(value);
  };
  current = {
    get initialChatZoom() { return preference ?? DEFAULT_CHAT_ZOOM; },
    select(value) {
      saveZoom(preferenceKey, value);
      applyPreference(value);
      onSelect?.(value);
    }
  };

  const wheelOptions = { capture: true, passive: false };
  const keyOptions = { capture: true };
  window.addEventListener('wheel', onWheel, wheelOptions);
  window.addEventListener('keydown', onKeydown, keyOptions);
  window.addEventListener('resize', updateViewport);
  window.addEventListener('storage', onStorage);

  return () => {
    window.removeEventListener('wheel', onWheel, wheelOptions);
    window.removeEventListener('keydown', onKeydown, keyOptions);
    window.removeEventListener('resize', updateViewport);
    window.removeEventListener('storage', onStorage);
    current = null;
    root.style.zoom = previousZoom;
    viewportProperties.forEach((name, index) => {
      if (previousViewport[index]) {
        root.style.setProperty(name, previousViewport[index]);
      } else {
        root.style.removeProperty(name);
      }
    });
    zoom = 1;
  };
}
