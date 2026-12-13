# プロジェクト概要

**WordAgent（文策AI）** は、AI エージェントを基盤とした執筆支援システムです。WPS Office や Microsoft Word などのオフィスソフトにアドインをインストールすることで、自然言語で AI エージェントと対話しながら **執筆提案**・**本文生成**・**構成最適化** などを行えます。

::: info
Windows の新バージョン WPS でアドインがフリーズする場合は、WPS 側の「設定 → ウィンドウ管理モードの切り替え」をマルチコンポーネントモードに変更してください。詳細は [issue #1](https://github.com/visresearch/WordAgent/issues/1) をご覧ください。
:::

> WordAgent（文策AI）：戦略的な執筆、よりスマートな表現

![WordAgent](/banner.png)

## システム概要

バックエンド API は FastAPI で構築され、フロントエンドのアドインとはストリーミング通信により LLM の出力をリアルタイム表示します。フロントエンドは Vue 3 と JavaScript で開発されており、書式付き Word 文書と構造化 JSON を双方向変換する **DocxJSON** コンバーターが中核を担います。

バックエンドのエージェント制御には LangChain と LangGraph を採用し、OpenAI / Anthropic 互換インターフェースでストリーミング出力とツール呼び出しを実行します。アドインとは WebSocket で通信し、PySide6 製のデスクトップアプリからサービス起動・アドイン導入・ログ確認を行えます。

**構造化された Word 文書** を安定して生成するため、HTML / CSS に近い JSON Schema を定義しています：

- **paragraphs**：複数の run 要素を含む段落配列
  - **pStyle**：段落スタイル ID（見出し 1、本文など）
  - **runs**：テキストブロック配列（最小単位）
    - **text**：テキスト本文
    - **rStyle**：文字スタイル ID（太字、赤色など）
  - **paraIndex**：位置特定用の段落インデックス
  - **paraID**：編集用の一意な段落識別子
- **styles**：段落スタイルと文字スタイルを集約した重複排除済みスタイル辞書

## 主な特長

1. **クロスプラットフォーム対応**：バックエンドアプリは Windows・Linux・macOS に対応し、WPS Office と Microsoft Word の両アドインを提供。
2. **ネイティブリッチテキスト**：Word の文書構造を理解し、既存の書式に沿ったコンテンツを生成。
3. **エージェントによる自律連携**：タスク目標と文書コンテキストを把握し、適切なツールを自律的に組み合わせて執筆・編集を実行。
4. **オープン＆フレキシブル**：カスタム API やローカルサービスに対応し、主要な LLM プロバイダーと高い互換性を確保。

## 画面プレビュー

| WPS アドイン画面 | バックエンド Qt デスクトップ画面 |
|:--:|:--:|
| ![WPS アドイン](/wps_addon.png) | ![Qt デスクトップ画面](/QtGUI.png) |

## 利用例

**シングルエージェント（Single Agent）モード**：たとえばユーザーが「実習目的を 5 つの箇条書きに書き換えて」と入力すると、エージェントは **特定 → 読み込み → 理解 → 編集** の流れで処理します。まず `search_document` で対象段落を特定し、`read_document` で内容を取得・分析した後、`delete_document` で旧段落を削除し、`generate_document` で新しい内容を挿入します。WPS アドインはネイティブの変更履歴と吹き出しコメントで差分を可視化するため、そのまま承諾または却下できます。

![文書生成とネイティブ変更履歴のデモ](/generate_document_2x.gif)

1 つの段落内だけの小規模な修正には `edit_document` を利用でき、段落属性や段落 ID を保ったまま本文を直接置き換えられます。表のセル編集に特に適しています。

![段落インプレース編集のデモ](/edit_document_2x.gif)

## プラグイン拡張

本プロジェクトは 3 種類の拡張機能（**MCP サーバー**・**スキル（Skill）**・**Python プラグイン**）に対応しています。

1. **MCP サーバーの例**：MCP サーバーを設定すると、エージェントが外部 API を組み込みツールと同様に呼び出せます。たとえば **Amap（高徳地図）MCP** と **チャート可視化 MCP サーバー** を組み合わせ、「長沙の今後 5 日間の天気を調べ、気温の折れ線グラフを描画して天気予報記事を書いて」と依頼すると、気象データ取得からグラフ画像 URL 生成・アドイン内描画までを自動で実行します。

![MCP 利用例](/mcp_example.png)

2. **スキル（Skill）の例**：Skill は再利用可能な執筆ルールやワークフロー（プロンプトテンプレート、ツール連携手順、専門領域の執筆ガイド）をまとめたパッケージです。有効化しておくと、タスクに応じてエージェントが適切な Skill を自動適用します。

![Skill 利用例](/skill-example.png)

3. **Python プラグインの例**：**設定 → プラグイン** から `wordagent-plugin-ocr` をインストールすると、画像入力非対応のモデルでも画像内テキストを OCR 認識できるようになります。各プラグインは独立した実行環境で動作し、インストール・削除・GitHub URL からのカスタム追加に対応します。詳細は [プラグイン管理](./plugins) をご覧ください。

## 外部エージェント連携

デスクトップアプリの **MCP サーバー** ページを有効にすると、Codex などの外部エージェントが `http://127.0.0.1:3880/mcp/` 経由で WPS / Microsoft Word の文書ツールを呼び出せます。対象文書のアドインサイドバーを開いておくだけで、読み込み・検索・編集・生成を実行できます。

![外部エージェント向けドキュメント MCP サーバー](/mcp-server.png)

接続手順・Codex の設定・ツール仕様は [外部 Agent 用ドキュメント MCP サーバー](./mcp-server) を参照してください。

## 開発者向けクイックスタート

### 動作環境

- Node.js v22.12.0
- wpsjs 2.2.3
- Python 3.11.14
- Windows 10/11、Ubuntu 22.04、macOS 10.15 以降

### フロントエンドアドインのビルド

```bash
cd frontend/wps_word_plugin       # WPS Word アドイン
cd frontend/microsoft_word_plugin # または Microsoft Word アドイン
pnpm install
pnpm build
```

### バックエンドサービスの起動

```bash
cd backend
uv run python main.py
```

## 対応オフィスソフト

| オフィスソフト | 対応バージョン |
|---------|---------|
| WPS Office（Linux） | 12.1.2.24722 以降 |
| WPS Office（Windows） | 12.1.0.28043 未満 |
| WPS Office（macOS） | [WPS アドイン](./wps-plugin) 対応版 |
| Microsoft Word（Windows・Web 版） | LTSC 2024 以降（WordApi 1.6 以降必須） |

## 開発ロードマップ

- [x] シングルエージェントモード対応
- [x] リモート MCP サーバー連携
- [x] ローカル MCP サーバーおよび Skill 連携
- [x] ドキュメント MCP サーバー経由での外部エージェント連携（WPS / Microsoft Word）
- [x] モデル別の生成パラメータおよび推論強度設定
- [x] コンテキスト圧縮
- [x] 短期・長期メモリ対応
- [x] 表・画像・数式を含む高度なリッチテキスト編集
- [ ] localhost 以外の LAN アクセスおよびクラウドデプロイ対応

## LLM API 動作確認状況

| モデル | ステータス |
|------|------|
| Qwen 3.6 Plus | ✅ 安定動作 |
| GLM-5.1 | ✅ 安定動作 |
| GPT 5.4 | ✅ 安定動作 |
| MiniMax M2.5 | ✅ 安定動作 |
| DeepSeek V4 Pro | ✅ 安定動作 |
| Claude Sonnet/Opus | ✅ 安定動作 |
| MiMo-V2.5 | ✅ 安定動作 |

> 推奨は **GPT シリーズ**、次いで **Qwen シリーズ** です。詳細は [評価レポート](https://github.com/visresearch/WordAgent/blob/master/backend/evaluation/README.md) をご覧ください。本ドキュメントでは DeepSeek V4 Pro を例に [モデル設定手順](./api-config) を解説しています。

開発にあたっては [Alibaba Cloud Bailian](https://bailian.console.aliyun.com/) および [OpenRouter](https://openrouter.ai/models?q=free) の無料枠を一部活用しています。

## ライセンス

本プロジェクトは [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) の下で公開されています。
