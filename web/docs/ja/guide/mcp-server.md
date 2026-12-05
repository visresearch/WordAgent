# 外部 Agent 用ドキュメント MCP サーバー

WordAgent（文策AI）は **ドキュメント MCP サーバー** を備えており、**Codex** などの MCP 対応外部エージェントから WPS / Microsoft Word の文書ツールを直接呼び出せます。タスク理解とツール選択は外部エージェント側が担い、WordAgent が開いているアドインサイドバーを通じてリアルタイムに文書を読み書きします。

| 用途 | 設定箇所 | 呼び出し方向 |
|---|---|---|
| [サードパーティ MCP サーバー](./mcp) | アドイン **設定 → MCP** | WordAgent 組み込みエージェントが検索・グラフ等の外部ツールを呼ぶ |
| ドキュメント MCP サーバー | デスクトップアプリ **MCPサーバー** | Codex などの外部エージェントが WordAgent の文書ツールを呼ぶ |

## サービスの起動

1. WordAgent デスクトップアプリを起動し、バックエンドを稼働させておきます。
2. 編集対象の WPS / Microsoft Word 文書を開き、WordAgent のアドインサイドバーを展開します。
3. デスクトップアプリの **MCPサーバー** ページで **起動** をクリックし、状態が「実行中」になったことを確認します。
4. 画面に表示された URL を外部クライアントへ登録します（トランスポート種別は **Streamable HTTP** を選択）。

![WordAgent ドキュメント MCP サーバー管理画面](/mcp-server.png)

デフォルトの接続アドレス：

```text
http://127.0.0.1:3880/mcp/
```

バックエンドのホストやポートを変更した場合は、デスクトップアプリ画面に表示される実際の URL を使用してください。外部クライアントからローカルの WordAgent サービスへ到達できる必要があります。

**停止** を押すとドキュメント MCP エンドポイントは無効化され、再度 **起動** すると利用可能になります。呼び出し中はバックエンド、オフィスソフト、および対象文書のアドインサイドバーを開いたままにしてください。

## Codex の設定

Codex CLI がインストールされたターミナルで以下を実行します：

```bash
codex mcp add wordagent --url http://127.0.0.1:3880/mcp/
codex mcp list
```

または `~/.codex/config.toml`（Windows の場合は `%USERPROFILE%\.codex\config.toml`）に次を追記します：

```toml
[mcp_servers.wordagent]
url = "http://127.0.0.1:3880/mcp/"
```

Codex CLI と IDE 拡張機能はこの設定を共有します。保存後に新しいセッションを開くか IDE 拡張機能を再読み込みし、Codex CLI 内で `/mcp` を実行して登録を確認できます。詳細は [OpenAI 公式 MCP ドキュメント](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) を参照してください。

接続後、たとえば次のように指示できます：

```text
wordagent MCP を使って現在の Word 文書を読み込み、元の見出しと段落スタイルを維持したまま「実習目的」を 5 つの箇条書きに修正してください。まず読み込み・検索で段落 ID を取得し、編集後に再読み込みして結果を確認してください。
```

## その他のクライアント設定

標準の `mcpServers` JSON 形式に対応するクライアントでは、デスクトップアプリに表示される構成をそのまま利用できます：

```json
{
  "mcpServers": {
    "wordagent": {
      "url": "http://127.0.0.1:3880/mcp/"
    }
  }
}
```

トランスポートを手動指定する必要がある場合は **Streamable HTTP** を選択してください。

## 呼び出し可能な文書ツール

| ツール | 機能 |
|---|---|
| `read_document` | 段落インデックスまたは `paraID` で文書を読み込む（`full` / `lightweight` モード対応） |
| `search_document` | テキスト正規表現や書式フィルターで対象段落を検索・特定 |
| `edit_document` | 段落スタイルを保持したまま指定段落の本文をインプレース置換 |
| `delete_document` | 開始・終了 `paraID` の連続範囲および表全体を一括削除 |
| `generate_document` | 書式付き構造化コンテンツを挿入（`insertParaID: 0` は文書先頭） |
| `insert_break` | 指定段落の後ろに改行・改ページ・次ページセクション区切りを挿入 |
| `adjust_document` | 全セクションのページ余白（cm 単位）を変更（一部辺の省略可） |
| `create_document` | 新しい空白 DOCX 文書を作成して開く |

### WPS と Microsoft Word の指定

ツール引数で `host: "wps"` を指定すると WPS、`host: "word"` を指定すると Microsoft Word が対象になります。片方のみ接続している場合は `host` を省略できますが、両方接続中は明示指定が必須です。

Microsoft Word 文書を読み込む例：

```json
{
  "host": "word",
  "docId": 0,
  "mode": "full"
}
```

Microsoft Word では `docId` は常に `0`（接続中サイドバーが属する文書）のみ有効です。複数文書の Word サイドバーが開いているとエラーになるため、対象文書のみ開いてください。WPS では `docId: 0` がアクティブ文書、0 以外の値で開いている別文書を指定できます。

`read_document` は `documentJson.meta.pageMarginsCm` に上下左右の余白（cm）を返します（セクションごとに異なる辺は `null`）。たとえば WPS 文書全セクションの余白を一括設定する例：

```json
{"host":"wps","docId":0,"pageMarginsCm":{"top":2.5,"bottom":2.5,"left":3,"right":2}}
```

`adjust_document` で省略した辺は各セクションの既存値が保持されます。Microsoft Word での余白読み書きには `WordApiDesktop 1.3` が必要です。

### 編集フローとスタイル

編集前に必ず `read_document` または `search_document` で最新の `paraID` を取得し、編集後に再読み込みしてください。`edit_document` の `runs` で `rStyle` ID を使う場合は、フル読み込みで取得した `styles` 辞書を併せて渡す必要があります（`rStyle` 省略時は既存の文字書式を保持）。

Microsoft Word で `create_document` を呼ぶと新規文書が開きます。以降その新規文書を操作するには、旧文書のサイドバーを閉じて新規文書側でアドインを開き直してください。

外部エージェントからの書き込みツールは組み込みチャットの承諾・却下キューを経由せず、アドイン側で直接実行されます。モデルや推論設定は外部クライアント側が管理し、WordAgent の [LLMモデルパラメータ](./api-config#llm-model-parameters) は組み込み Agent / Ask チャットのみに適用されます。

## 稼働状態の確認

デスクトップアプリにはサービス状態と **最近アクティブなクライアント** が表示されます。クライアントは MCP リクエスト後約 2 分間一覧に表示されます（最近の活動履歴を示すもので、常時接続中を厳密に示すものではありません）。

「プラグインページが未接続」と表示される場合は、対象文書で WordAgent のアドインサイドバーを開いてください。HTTP 503 が返る場合は **MCPサーバー** ページでサービスが起動済みか、およびバックエンドが正常稼働しているかを確認してください。

表の削除は統一して `delete_document` を使用します（例：`{"host":"wps","docId":0,"startParaID":145448706,"endParaID":130618599}`）。2 つの ID は最新の読み込み結果から取得した文書順序上の先頭・末尾段落であり、数値範囲ではありません。`endParaID` 省略時は 1 段落のみ削除します。表全体を削除する場合は表オブジェクトの `paraID` / `endParaID` をそのまま指定します。表の一部のみを跨ぐ範囲は拒否され、文書は変更されません。旧 `paraIDs` リスト引数は廃止されています。
