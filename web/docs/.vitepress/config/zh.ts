import { defineConfig, type DefaultTheme } from 'vitepress'

export const zh = defineConfig({
  lang: 'zh-CN',
  title: 'WordAgent | 文策AI',
  description: '文策AI——基于WPS/Microsoft Word加载项的AI辅助写作系统',

  themeConfig: {
    nav: nav(),

    sidebar: {
      '/guide/': sidebarGuide(),
    },

    footer: {
      message: '基于 Apache License 2.0 开源协议',
      copyright: 'Copyright © 2026 WordAgent',
    },

    docFooter: {
      prev: '上一页',
      next: '下一页',
    },

    outline: {
      label: '页面导航',
    },

    returnToTopLabel: '回到顶部',
    sidebarMenuLabel: '菜单',
    darkModeSwitchLabel: '主题',
    lightModeSwitchTitle: '切换到浅色模式',
    darkModeSwitchTitle: '切换到深色模式',
    langMenuLabel: '切换语言',

    notFound: {
      title: '页面未找到',
      quote: '当前链接可能已移动或不存在，请检查地址或返回首页。',
      linkLabel: '返回首页',
      linkText: '返回首页',
    },
  },
})

function nav(): DefaultTheme.NavItem[] {
  return [
    { text: '首页', link: '/' },
    { text: '快速开始', link: '/guide/quick-start' },
    { text: '下载', link: 'https://github.com/visresearch/WordAgent/releases' },
  ]
}

function sidebarGuide(): DefaultTheme.SidebarItem[] {
  return [
    {
      text: '快速开始',
      items: [
        { text: '快速开始', link: '/guide/quick-start' },
        { text: '项目简介', link: '/guide/introduction' },
        { text: '项目架构', link: '/guide/architecture' },
        { text: '安装方式', link: '/guide/installation' },
      ],
    },
    {
      text: '使用说明',
      items: [
        { text: '安装 WPS Word 加载项', link: '/guide/wps-plugin' },
        { text: '启动 Microsoft Word 加载项', link: '/guide/msword-plugin' },
        { text: '配置模型与 LLM 参数', link: '/guide/api-config' },
        { text: '使用说明', link: '/guide/usage' },
        { text: '个性化配置', link: '/guide/personalization' },
        { text: '第三方 MCP 配置', link: '/guide/mcp' },
        { text: '外部 Agent 文档 MCP', link: '/guide/mcp-server' },
        { text: 'Skill 配置', link: '/guide/skills' },
        { text: '插件管理', link: '/guide/plugins' },
        { text: '数据管理', link: '/guide/data-management' },
        { text: '如何提问', link: '/guide/how-to-ask' },
        { text: '功能按钮说明', link: '/guide/features' },
        { text: '常见问题', link: '/guide/faq' },
      ],
    },
    {
      text: '关于',
      items: [
        { text: '关于作者', link: '/guide/about' },
        { text: '赞赏支持', link: '/guide/sponsor' },
      ],
    },
  ]
}
