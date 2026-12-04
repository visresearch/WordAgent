import { defineConfig, type DefaultTheme } from 'vitepress'

export const en = defineConfig({
  lang: 'en-US',
  title: 'WordAgent | WenCe AI',
  description: 'WordAgent — An AI agent-powered writing assistance system for WPS & Microsoft Word',

  themeConfig: {
    nav: nav(),

    sidebar: {
      '/en/guide/': sidebarGuide(),
    },

    footer: {
      message: 'Released under the Apache License 2.0',
      copyright: 'Copyright © 2026 WordAgent',
    },

    docFooter: {
      prev: 'Previous page',
      next: 'Next page',
    },

    outline: {
      label: 'On this page',
    },

    returnToTopLabel: 'Return to top',
    sidebarMenuLabel: 'Menu',
    darkModeSwitchLabel: 'Appearance',
    lightModeSwitchTitle: 'Switch to light theme',
    darkModeSwitchTitle: 'Switch to dark theme',
    langMenuLabel: 'Change language',

    notFound: {
      title: 'PAGE NOT FOUND',
      quote: 'The page you are looking for may have moved or does not exist.',
      linkLabel: 'Go to home',
      linkText: 'Take me home',
    },
  },
})

function nav(): DefaultTheme.NavItem[] {
  return [
    { text: 'Home', link: '/en/' },
    { text: 'Quick Start', link: '/en/guide/quick-start' },
    { text: 'Download', link: 'https://github.com/visresearch/WordAgent/releases' },
  ]
}

function sidebarGuide(): DefaultTheme.SidebarItem[] {
  return [
    {
      text: 'Getting Started',
      items: [
        { text: 'Quick Start', link: '/en/guide/quick-start' },
        { text: 'Project Overview', link: '/en/guide/introduction' },
        { text: 'System Architecture', link: '/en/guide/architecture' },
        { text: 'Installation', link: '/en/guide/installation' },
      ],
    },
    {
      text: 'User Guide',
      items: [
        { text: 'Install WPS Word Add-in', link: '/en/guide/wps-plugin' },
        { text: 'Launch Microsoft Word Add-in', link: '/en/guide/msword-plugin' },
        { text: 'Models & LLM Parameters', link: '/en/guide/api-config' },
        { text: 'Usage Guide', link: '/en/guide/usage' },
        { text: 'Personalization', link: '/en/guide/personalization' },
        { text: 'Third-Party MCP Servers', link: '/en/guide/mcp' },
        { text: 'External Agent Document MCP', link: '/en/guide/mcp-server' },
        { text: 'Skills Configuration', link: '/en/guide/skills' },
        { text: 'Plugin Management', link: '/en/guide/plugins' },
        { text: 'Data Management', link: '/en/guide/data-management' },
        { text: 'How to Prompt', link: '/en/guide/how-to-ask' },
        { text: 'Features & Controls', link: '/en/guide/features' },
        { text: 'FAQ', link: '/en/guide/faq' },
      ],
    },
    {
      text: 'About',
      items: [
        { text: 'About the Author', link: '/en/guide/about' },
        { text: 'Sponsor & Support', link: '/en/guide/sponsor' },
      ],
    },
  ]
}
