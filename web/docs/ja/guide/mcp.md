# サードパーティ MCP サーバーの設定

MCP（Model Context Protocol）は、AI に **外部ツールやデータソース** を接続するためのオープンプロトコルであり、エージェントの能力を大きく拡張できます。

このページでは、アドインの **設定 → MCP** から WordAgent 組み込みエージェントへサードパーティツールを追加する方法を解説します。Codex などの外部エージェントから WPS / Microsoft Word を操作したい場合は、[外部 Agent 用ドキュメント MCP サーバー](./mcp-server) を参照し、デスクトップアプリの **MCPサーバー** ページからサービスを起動してください。

## 組み込みのウェブ検索

Windows、Linux、macOS 版には Node.js と `open-websearch` が同梱されています。Node.js の追加インストールや npx の実行は不要です。**設定 → MCP** で **open-websearch** を展開し、**接続テスト** を押すと、ローカルの stdio 接続とツール一覧を確認できます。

Agent と質問応答モードでは既定で有効です。検索語や URL は、保存したプロキシ設定に従って検索エンジンや対象サイトに送信されます。実際の検索にはネットワーク接続が必要です。無効にするにはスイッチを切り、設定を保存してください。

## MCP とは

MCP を利用すると、AI から次のような外部ツールを呼び出せます：

- データベースやローカルファイルの検索
- 外部 API の呼び出し（天気・株価・Web 検索など）
- スクリプトやコマンドの実行
- 社内システムとの連携

WordAgent のエージェントは、設定された MCP サーバーのツールをコード変更なしで自動的に検出・利用します。

## ModelScope を利用したリモート MCP サーバーの設定

[ModelScope MCP Hub](https://www.modelscope.cn/mcp) には、すぐに使えるリモート MCP サーバーが多数公開されています（主に中国語 UI ですが、他のプロバイダーが提供する標準の Streamable HTTP やローカル `stdio` MCP サーバーも同様に接続できます）。

ここでは代表的な例として **Tavily 検索（`tavily-mcp`）** と **チャート可視化 MCP サーバー（`mcp-server-chart`）** の設定手順を紹介します。

### Tavily 検索（`tavily-mcp`）

**Tavily 検索** は AI エージェント向けの Web 検索・ページ取得ツールで、最新情報の収集能力を大きく高めます。

![ModelScope MCP Hub](/modelscope.png)

![Tavily MCP 設定画面](/modelscope_tavily.png)

対象ページを開き、右側の **サービス設定** で `TAVILY_API_KEY` を入力し、トランスポートを `Streamable Http`、認証を `なし`、有効期間を `長期有効` に設定してサービスを生成すると、次のような JSON 設定を取得できます：

```json
{
  "mcpServers": {
    "tavily-mcp": {
      "type": "streamable_http",
      "url": "https://mcp.api-inference.modelscope.net/xxxxxxxxxxxxxx/mcp"
    }
  }
}
```

この JSON を WordAgent の設定パネル **MCP** タブの構成欄に貼り付けて保存します。

![WordAgent の MCP 設定画面](/mcp.png)

### チャート可視化 MCP サーバー（`mcp-server-chart`）

**チャート可視化 MCP サーバー** は折れ線グラフ・棒グラフ・円グラフなどの画像を生成し、画像 URL を直接返してくれるため、データ分析やレポート作成に最適です。

![チャート可視化 MCP サーバー](/mcp-server-chart.png)

WordAgent での実行イメージ：

![MCP チャート描画例](/mcp_example.png)

::: tip ヒント
現在使っていない MCP サーバーは無効化しておくと、エージェントの誤呼び出しやトークン消費を抑えられます。
:::

## 接続テスト

設定後、**接続テスト** ボタンで動作を確認できます。リモートサーバーの場合は指定トランスポートで MCP 初期化ハンドシェイクを実行し、画面に「接続成功」と表示されて初めて疎通確認完了となります（ローカルテスト API の HTTP 200 は結果返却のみを意味します）。`Streamable HTTP` では GET リクエストに対して HTTP 405 を返す仕様が許容されているため、テストは POST で初期化を行います。手動で追加したローカル `stdio` 構成ではコマンドの利用可否をチェックします。

## おすすめ MCP サーバー一覧（随時更新）

| MCP サーバー名 | 概要 | リンク | Hosted | Local |
|---|---|---|:---:|:---:|
| `tavily-mcp` | Web 検索およびページ本文抽出 | https://www.modelscope.cn/mcp/servers/@tavily-ai/tavily-mcp | ✅ | ✅ |
| `mcp-server-chart` | 可視化チャート画像生成 | https://www.modelscope.cn/mcp/servers/antvis/mcp-server-chart | ✅ | ✅ |
| `amap-maps` | Amap（高徳地図）の地図・気象情報ツール | https://www.modelscope.cn/mcp/servers/@amap/amap-maps | ✅ | ✅ |
| `bailian-image-gen-edited` | Alibaba Cloud Bailian の画像生成・編集 | https://www.modelscope.cn/mcp/servers/Thetail/bailian-image-gen-edited | ✅ | ✅ |
| `mcp-trends-hub` | 各プラットフォームのトレンド分析 | https://www.modelscope.cn/mcp/servers/@baranwang/mcp-trends-hub | ✅ | ✅ |
| `MCP-AIFetcher` | ヘッドレス Playwright による Web クローラー | https://www.modelscope.cn/mcp/servers/chevalblanc/MCP-AIFetcher | ✅ | ✅ |
| `fetch` | 標準 MCP Web コンテンツ取得サーバー | https://www.modelscope.cn/mcp/servers/@modelcontextprotocol/fetch | ✅ | ✅ |
| `drawio-mcp` | Draw.io ベースの作図ツール | https://github.com/jgraph/drawio-mcp | ❌ | ✅ |
| `excalidraw` | Excalidraw 作図 MCP サーバー | https://github.com/excalidraw/excalidraw-mcp | ❌ | ✅ |
| `everything` | MCP の全機能を検証できるテスト用サーバー | https://www.modelscope.cn/mcp/servers/@modelcontextprotocol/everything | ❌ | ✅ |
