import { defineConfig, type DefaultTheme } from 'vitepress'

export const ja = defineConfig({
  lang: 'ja-JP',
  title: 'WordAgent | 文策AI',
  description: 'WordAgent（文策AI）——WPS / Microsoft Word アドイン対応の AI エージェント執筆支援システム',

  themeConfig: {
    nav: nav(),

    sidebar: {
      '/ja/guide/': sidebarGuide(),
    },

    footer: {
      message: 'Apache License 2.0 に基づき公開',
      copyright: 'Copyright © 2026 WordAgent',
    },

    docFooter: {
      prev: '前のページ',
      next: '次のページ',
    },

    outline: {
      label: '目次',
    },

    returnToTopLabel: 'トップへ戻る',
    sidebarMenuLabel: 'メニュー',
    darkModeSwitchLabel: '外観',
    lightModeSwitchTitle: 'ライトテーマに切り替え',
    darkModeSwitchTitle: 'ダークテーマに切り替え',
    langMenuLabel: '言語を切り替え',

    notFound: {
      title: 'ページが見つかりません',
      quote: 'お探しのページは移動したか、存在しない可能性があります。',
      linkLabel: 'ホームへ戻る',
      linkText: 'ホームへ戻る',
    },
  },
})

function nav(): DefaultTheme.NavItem[] {
  return [
    { text: 'ホーム', link: '/ja/' },
    { text: 'クイックスタート', link: '/ja/guide/quick-start' },
    { text: 'ダウンロード', link: 'https://github.com/visresearch/WordAgent/releases' },
  ]
}

function sidebarGuide(): DefaultTheme.SidebarItem[] {
  return [
    {
      text: 'はじめに',
      items: [
        { text: 'クイックスタート', link: '/ja/guide/quick-start' },
        { text: 'プロジェクト概要', link: '/ja/guide/introduction' },
        { text: 'システムアーキテクチャ', link: '/ja/guide/architecture' },
        { text: 'インストール方法', link: '/ja/guide/installation' },
      ],
    },
    {
      text: '利用ガイド',
      items: [
        { text: 'WPS Word アドインのインストール', link: '/ja/guide/wps-plugin' },
        { text: 'Microsoft Word アドインの起動', link: '/ja/guide/msword-plugin' },
        { text: 'モデルと LLM パラメータ設定', link: '/ja/guide/api-config' },
        { text: '基本操作ガイド', link: '/ja/guide/usage' },
        { text: 'パーソナライズ設定', link: '/ja/guide/personalization' },
        { text: 'サードパーティ MCP サーバー', link: '/ja/guide/mcp' },
        { text: '外部 Agent 用ドキュメント MCP', link: '/ja/guide/mcp-server' },
        { text: 'スキル（Skill）設定', link: '/ja/guide/skills' },
        { text: 'プラグイン管理', link: '/ja/guide/plugins' },
        { text: 'データ管理', link: '/ja/guide/data-management' },
        { text: 'プロンプトの書き方', link: '/ja/guide/how-to-ask' },
        { text: '機能・ボタン説明', link: '/ja/guide/features' },
        { text: 'よくある質問（FAQ）', link: '/ja/guide/faq' },
      ],
    },
    {
      text: 'その他',
      items: [
        { text: '作者について', link: '/ja/guide/about' },
        { text: 'スポンサー・支援', link: '/ja/guide/sponsor' },
      ],
    },
  ]
}
