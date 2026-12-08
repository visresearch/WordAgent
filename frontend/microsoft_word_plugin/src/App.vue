<template>
  <div class="app-container">
    <div class="top-nav">
      <a
        href="#"
        class="nav-btn"
        :class="{ active: $route.path === '/aichat' }"
        :title="$t('nav.chat')"
        @click.prevent="onNavAichat"
      >
        <img :src="robotIcon" width="18" height="18" alt="" />
      </a>
      <button
        type="button"
        class="nav-btn"
        :class="{ active: sessionState.visible, 'nav-btn-disabled': chatState.aiBusy }"
        :aria-disabled="chatState.aiBusy ? 'true' : 'false'"
        :title="$t('nav.history')"
        @click="toggleSession"
      >
        <img :src="sessionIcon" width="16" height="16" alt="" />
      </button>
      <button
        type="button"
        class="nav-btn"
        :class="{ 'nav-btn-disabled': chatState.aiBusy }"
        :aria-disabled="chatState.aiBusy ? 'true' : 'false'"
        :title="$t('templates.title')"
        :aria-label="$t('templates.title')"
        @click="openDialog('templates')"
      >
        <img :src="templatesIcon" width="16" height="16" alt="" />
      </button>
      <button
        type="button"
        class="nav-btn"
        :class="{ 'nav-btn-disabled': chatState.aiBusy }"
        :aria-disabled="chatState.aiBusy ? 'true' : 'false'"
        :title="$t('nav.settings')"
        @click="openDialog('setting')"
      >
        <img :src="settingIcon" width="16" height="16" alt="" />
      </button>
      <button
        type="button"
        class="nav-btn"
        :class="{ 'nav-btn-disabled': chatState.aiBusy }"
        :aria-disabled="chatState.aiBusy ? 'true' : 'false'"
        :title="$t('nav.about')"
        @click="openDialog('about')"
      >
        <img :src="aboutIcon" width="16" height="16" alt="" />
      </button>
      <a
        href="#"
        class="nav-btn"
        :class="{ active: $route.path === '/debug', 'nav-btn-disabled': chatState.aiBusy }"
        :aria-disabled="chatState.aiBusy ? 'true' : 'false'"
        :title="$t('nav.debug')"
        @click.prevent="go('/debug')"
      >
        <img :src="debugIcon" width="16" height="16" alt="" />
      </a>
    </div>
    <div class="app-content">
      <RouterView />
    </div>
  </div>
</template>

<script>
import robotIcon from '../../shared/assets/icons/robot.svg';
import sessionIcon from '../../shared/assets/icons/session.svg';
import templatesIcon from '../../shared/assets/icons/template.svg';
import settingIcon from '../../shared/assets/icons/setting.svg';
import aboutIcon from '../../shared/assets/icons/about.svg';
import debugIcon from '../../shared/assets/icons/debug.svg';
import { sessionState } from './sessionState.js';
import { chatState } from './chatState.js';
import { openOfficeDialog } from './officeDialog.mjs';
import { createDocumentFromTemplate } from './components/js/templateDocuments.js';

export default {
  name: 'App',
  data() {
    return {
      robotIcon,
      sessionIcon,
      templatesIcon,
      settingIcon,
      aboutIcon,
      debugIcon,
      sessionState,
      chatState
    };
  },
  methods: {
    _navBlocked() {
      return !!this.chatState.aiBusy;
    },
    go(path) {
      if (this._navBlocked()) {
        return;
      }
      if (this.$route.path !== path) {
        this.$router.push(path);
      }
    },
    openDialog(view) {
      if (this._navBlocked()) {
        return;
      }
      openOfficeDialog(view, { createDocumentFromTemplate });
    },
    onNavAichat() {
      if (this._navBlocked()) {
        return;
      }
      if (this.$route.path !== '/aichat') {
        this.$router.push('/aichat');
      }
    },
    toggleSession() {
      if (this._navBlocked()) {
        return;
      }
      if (this.$route.path !== '/aichat') {
        this.$router.push('/aichat');
        sessionState.manualValue = true;
        return;
      }
      sessionState.manualValue = !sessionState.manualValue;
    }
  }
};
</script>

<style scoped>
.app-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
}
.top-nav {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  padding: 6px 8px;
  background: var(--ui-panel, #fff);
  border-bottom: 1px solid var(--ui-line, #e8e8e8);
  flex-shrink: 0;
}
.nav-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 6px;
  color: var(--ui-secondary, #888);
  text-decoration: none;
  transition: all 0.2s;
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
}
.nav-btn:hover {
  background: var(--ui-hover, #f0f0f0);
  color: var(--ui-text, #555);
}
.nav-btn.active {
  background: var(--ui-hover, #f0f4ff);
  color: var(--ui-accent, #667eea);
}
.nav-btn.nav-btn-disabled {
  opacity: 0.35;
  color: var(--ui-muted, #b8b8b8);
  background: transparent;
  cursor: not-allowed;
  pointer-events: none;
}
.nav-btn.nav-btn-disabled:hover {
  background: transparent;
  color: var(--ui-muted, #b8b8b8);
}
.app-content {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
</style>
