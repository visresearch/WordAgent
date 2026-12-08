<template>
  <div class="about-container">
    <div class="about-content">
      <!-- 项目图标和名称 -->
      <div class="project-info">
        <div class="project-icon">
          <img class="icon-logo" src="../../../../shared/assets/icons/robot.svg" alt="WenCe AI" />
        </div>
        <h1 class="project-name">
          {{ $t('about.product') }}
        </h1>
        <p class="project-subtitle">
          WenCe AI Assistant
        </p>
      </div>

      <!-- 版本信息 -->
      <div class="info-section">
        <div class="info-item">
          <span class="info-label">{{ $t('about.version') }}</span>
          <span class="info-value">{{ version || $t('about.unknownVersion') }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">{{ $t('about.pluginType') }}</span>
          <span class="info-value">{{ $t('about.wpsPlugin') }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">{{ $t('about.developer') }}</span>
          <span class="info-value">{{ $t('about.developerName') }}</span>
        </div>
      </div>

      <!-- 项目链接 -->
      <div class="links-section">
        <h3>{{ $t('about.links') }}</h3>
        <div class="link-list">
          <a
            v-for="link in links"
            :key="link.href"
            :href="link.href"
            class="link-item"
            target="_blank"
            rel="noopener noreferrer"
            @click="openProjectLink($event, $t('about.openLinkFailed'))"
          >
            <img class="link-icon" :src="link.icon" :alt="link.alt || ''" />
            <span>{{ $t(link.label) }}</span>
          </a>
        </div>
      </div>

      <!-- 版权信息 -->
      <div class="copyright">
        <p>© 2026 WenCe Team. All rights reserved.</p>
        <p class="license">
          Licensed under Apache 2.0 License
        </p>
      </div>
    </div>
  </div>
</template>

<script>
import githubIcon from '../../../../shared/assets/icons/github.svg';
import webIcon from '../../../../shared/assets/icons/web.svg';
import helpIcon from '../../../../shared/assets/icons/help.svg';
import issueIcon from '../../../../shared/assets/icons/issue.svg';
import sponsorIcon from '../../../../shared/assets/icons/sponsor.svg';
import api from '../js/api.js';
import { openProjectLink } from '../js/util.js';

export default {
  name: 'AboutPane',
  data() {
    return {
      version: '',
      links: [
        { label: 'about.github', icon: githubIcon, alt: 'GitHub', href: 'https://github.com/visresearch/WordAgent' },
        { label: 'about.docs', icon: webIcon, href: 'https://visresearch.github.io/WordAgent/' },
        { label: 'about.qqGroup', icon: helpIcon, href: 'https://visresearch.github.io/WordAgent/guide/about.html#qq-交流群' },
        { label: 'about.issues', icon: issueIcon, href: 'https://github.com/visresearch/WordAgent/issues' },
        { label: 'about.sponsor', icon: sponsorIcon, href: 'https://visresearch.github.io/WordAgent/guide/sponsor.html' }
      ]
    };
  },
  mounted() {
    this.loadVersion();
  },
  methods: {
    openProjectLink,
    async loadVersion() {
      const result = await api.getAppVersion();
      const version = result.success ? result.data?.version : '';
      if (version) {
        this.version = version;
      }
    },
    closeDialog() {
      // 关闭 WPS 对话框
      try {
        window.close();
      } catch (e) {
        console.error('关闭对话框失败:', e);
      }
    }
  }
};
</script>

<style scoped>
.about-container {
  display: flex;
  flex-direction: column;
  height: var(--wps-viewport-height, 100vh);
  width: 100%;
  background: var(--ui-panel, #ffffff);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  box-sizing: border-box;
  overflow: hidden;
}

.about-content {
  flex: 1;
  overflow-y: auto;
  padding: 32px 24px;
  background: linear-gradient(180deg, var(--ui-canvas, #f8f9fa) 0%, var(--ui-panel, #ffffff) 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
}

/* 项目信息 */
.project-info {
  text-align: center;
  margin-bottom: 32px;
}

.project-icon {
  width: 100px;
  height: 100px;
  margin: 0 auto 20px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  border-radius: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 8px 24px rgba(102, 126, 234, 0.25);
}

.icon-logo {
  width: 60px;
  height: 60px;
  fill: white;
}

.project-name {
  margin: 0 0 8px 0;
  font-size: 28px;
  font-weight: 700;
  color: var(--ui-text, #333);
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}

.project-subtitle {
  margin: 0;
  font-size: 14px;
  color: var(--ui-secondary, #888);
  font-weight: 500;
  letter-spacing: 1px;
}

/* 信息区域 */
.info-section {
  width: 100%;
  max-width: 400px;
  background: var(--ui-panel, white);
  border-radius: 12px;
  padding: 20px;
  margin-bottom: 24px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.info-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid var(--ui-line, #f0f0f0);
}

.info-item:last-child {
  border-bottom: none;
}

.info-label {
  font-size: 14px;
  color: var(--ui-secondary, #666);
  font-weight: 500;
}

.info-value {
  font-size: 14px;
  color: var(--ui-text, #333);
  font-weight: 600;
}

/* 链接区域 */
.links-section {
  width: 100%;
  max-width: 400px;
  margin-bottom: 24px;
}

.links-section h3 {
  margin: 0 0 16px 0;
  font-size: 16px;
  color: var(--ui-text, #333);
  font-weight: 600;
}

.link-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.link-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: var(--ui-panel, white);
  border-radius: 10px;
  text-decoration: none;
  color: var(--ui-accent, #5f69d9);
  transition: all 0.2s;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.04);
}

.link-item:visited {
  color: var(--ui-accent, #5f69d9);
}

.link-item:hover {
  background: var(--ui-canvas, #f6f5ff);
  color: var(--ui-accent, #6c52dd);
  transform: translateX(4px);
  box-shadow: 0 4px 12px rgba(102, 126, 234, 0.15);
}

.link-icon {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  filter: brightness(0) saturate(100%) invert(45%) sepia(60%) saturate(855%) hue-rotate(214deg) brightness(95%) contrast(92%);
}

.link-item:hover .link-icon {
  filter: brightness(0) saturate(100%) invert(38%) sepia(49%) saturate(1068%) hue-rotate(228deg) brightness(99%) contrast(95%);
}

.link-item span {
  font-size: 14px;
  font-weight: 500;
}

/* 版权信息 */
.copyright {
  text-align: center;
  margin-top: auto;
  padding-top: 24px;
}

.copyright p {
  margin: 4px 0;
  font-size: 12px;
  color: var(--ui-muted, #999);
}

.license {
  color: var(--ui-muted, #bbb);
}
</style>
