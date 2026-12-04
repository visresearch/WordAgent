# システムアーキテクチャ

## 全体設計

WordAgent は FastAPI でバックエンド API を構築し、WPS / Microsoft Word アドインと WebSocket 経由で通信することで、LLM の出力・ツール呼び出し状態・エラー情報をリアルタイムに表示します。

- **フロントエンド**：Vue 3 + JavaScript で開発。書式付き Word 文書と JSON を双方向変換する DocxJSON コンバーターを搭載しています。
- **バックエンド**：Python・LangChain・LangGraph でエージェントを制御し、OpenAI / Anthropic 互換 API によるストリーミング出力とツール呼び出しを実行。PySide6 製のデスクトップ管理画面を同梱しています。
- **外部エージェント連携**：Streamable HTTP 方式のドキュメント MCP サーバーを通じて、Codex などの外部クライアントに WPS / Microsoft Word 文書ツールを提供。リクエストはアドインの WebSocket ブリッジ経由で対象文書上にて実行されます。

## 文書データ構造

構造化 Word 文書の安定した生成が本プロジェクトの中核です。バックエンドの `DocumentOutput` モデルは内容とスタイルを分離しており、`paragraphs` が順序付きコンテンツストリームを保持し、`styles` が重複排除されたスタイル配列を保持します。各コンテンツノードは `pS_N`・`rS_N`・`cS_N`・`tS_N` 形式の ID でスタイルを参照し、HTML 要素が CSS ルールを参照する仕組みに似ています。

![DocxJSON スキーマ図](/json_schema.png)

`styles` 内の各値は文字列・数値・真偽値の配列であり、`null` は含められません。コンテンツノードから参照されるすべてのスタイル ID は必ず `styles` に定義されている必要があります。

| スタイル ID | 最小要素数 | 配列の並び順 | 意味 |
|---|---|---|---|
| `pS_N` | 9 | `[alignment, lineSpacing, indentLeft, indentRight, indentFirstLine, spaceBefore, spaceAfter, styleName, lineSpacingRule]` | 配置、行間、左インデント、右インデント、1行目インデント、段落前間隔、段落後間隔、スタイル名、行間ルール |
| `rS_N` | 11 | `[fontName, fontSize, bold, italic, underline, underlineColor, color, highlight, strikethrough, superscript, subscript]` | フォント名、サイズ、太字、斜体、下線、下線色、文字色、強調表示、取り消し線、上付き、下付き |
| `cS_N` | 4 | `[rowSpan, colSpan, alignment, verticalAlignment]` | 行結合数、列結合数、水平配置、垂直配置 |
| `tS_N` | 1 | `[tableAlignment]` | 表の配置 |

段落配置は `left`・`center`・`right`・`justify`、色は `#RRGGBB` 形式です。主な下線値は `0`（なし）・`1`（一重線）・`3`（二重線）・`4`（破線）・`6`（太線）・`11`（波線）です。表配置は `0`（左）・`1`（中央）・`2`（右）、行高さルールは `0`（自動）・`1`（最小値）・`2`（固定値）です。

## Agent Loop アーキテクチャ

**Agent** モードと **Ask** モードはいずれも ReAct ループを採用しています。**Agent** は文書の読み取りと編集の両方を実行でき、**Ask** は読み取り・検索・分析のみに限定され、Word 本文の生成や削除は行いません。

![シングルエージェントループ構成](/single_agent_loop.png)

主なツール一覧：

- **`read_document` / `search_document`**：文書内容の読み込みおよびテキスト・書式条件での段落検索
- **`generate_document` / `edit_document` / `delete_document`**：新規構造化コンテンツの挿入、段落のインプレース書き換え、段落・表の削除（Ask モード不可。`edit_document` は元の `pStyle` を保持）
- **`create_document` / `insert_break`**：新規空白文書の作成、または改行・改ページ・セクション区切りの挿入
- **`load_skill_context`**：有効化された Skill をタスクに応じて読み込み
- **`list_file` / `read_file` / `edit_file`**：プロジェクトディレクトリ内のタスクファイル操作
- **`python_repl`**：データ処理用の Python コード実行（Agent モードのみ）
- **MCP ツール**：ユーザーが設定した検索・グラフ描画などの外部サービス呼び出し

現在提供されているのは Agent と Ask の 2 モードです。既存段落を 1 つだけ書き換える場合は `edit_document(paraID, runs)` により段落スタイルを維持したまま本文を直接置き換えます。Ask モードでは Word 文書の生成・削除は一切行われません。

## モデルパラメータとドキュメント MCP

組み込みの Agent / Ask チャットでは、「プロバイダー + モデル」ごとに保存された **Temperature**・**Top-p**・**Max Tokens**・**Reasoning Effort** をローカルデータベースから読み込みます。UI 設定方法は [LLMモデルパラメータの編集](./api-config#llm-model-parameters) を参照してください。

MCP には 2 つの呼び出し方向があります：

| 方向 | 設定箇所 | 用途 |
|---|---|---|
| WordAgent → サードパーティ MCP | アドイン **設定 → MCP** | 組み込みエージェントに検索・グラフ描画などの外部ツールを追加 |
| 外部 Agent → WordAgent ドキュメント MCP | デスクトップアプリ **MCPサーバー** | Codex などの外部クライアントから WPS / Microsoft Word 文書ツールを呼び出す |

外部ドキュメント MCP の既定エンドポイントは `http://127.0.0.1:3880/mcp/` です。呼び出し中は対象文書のアドインサイドバーを開いておく必要があります。外部エージェントは自身のモデル・推論設定を使用し、WordAgent のモデルパラメータは組み込みチャットに適用されます。詳細は [外部 Agent 用ドキュメント MCP サーバー](./mcp-server) をご覧ください。

## LangSmith 連携

LangSmith によるエージェント実行トレースと分析に対応しており、デバッグやプロンプト・ツール改善に役立ちます。

![LangSmith トレース](/Langsmith.png)

## フロントエンド・バックエンド API 概要

![API 概要](/api.jpg)

表の行サイズは並列な 1 次元配列で表します。`rowHeights: [25, 30]` は上から順の行高さ（ポイント）、`rowHeightRules: [1, 2]` は最小値・固定値（`0` は自動）を表します。読み込み時の `paraID` / `endParaID` は表の先頭・末尾段落アンカー、`pageStart` / `pageEnd` は取得可能なネイティブ物理ページ番号です。表の削除は独立した表 ID やセル単位の消去ではなく、表全体を包含する `delete_document(startParaID, endParaID)` で統一的に行います。
