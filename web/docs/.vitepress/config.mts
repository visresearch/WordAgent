import { defineConfig } from 'vitepress'
import { shared } from './config/shared'
import { zh } from './config/zh'
import { en } from './config/en'
import { ja } from './config/ja'

// https://vitepress.dev/reference/site-config
export default defineConfig({
  ...shared,
  locales: {
    root: { label: '简体中文', ...zh },
    en: { label: 'English', ...en },
    ja: { label: '日本語', ...ja },
  },
})
