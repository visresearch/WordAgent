# クイックスタート

## 1. WordAgent（文策AI）をダウンロードして起動する

一般ユーザーは [GitHub Releases](https://github.com/visresearch/WordAgent/releases) からお使いのプラットフォーム向けパッケージをダウンロードしてください：

| プラットフォーム | 推奨ファイル |
|---|---|
| Windows 10/11 | `wence_ai-windows-x86_64-installer.exe` |
| Ubuntu / Debian | `wence_ai-linux-x86_64.deb` |
| macOS Apple Silicon | `wence_ai-macos-arm64.dmg` |

- WPS Office：Linux 版 12.1.2.24722 以降、Windows 版 12.1.0.28043 未満
- Microsoft Word（Windows・Web 版）：LTSC 2024 以降（WordApi 1.6 以降）

**WenCe AI / 文策AI** をインストールして起動します。ポータブル版アーカイブ、Intel Mac、およびソースからの実行手順は [インストール方法](./installation) をご覧ください。

## 2. Word アドインを読み込む

お使いのオフィスソフトに応じたガイドを参照してください：

- [WPS Word アドインのインストール](./wps-plugin)：Windows・Linux・macOS の WPS Office 向け。
- [Microsoft Word アドインの起動](./msword-plugin)：Windows・macOS および Word for the web 向け。

インストールが完了すると、Word のサイドバー（タスクウィンドウ）に WordAgent が表示されます。

## 3. DeepSeek V4 Pro を設定する

1. サイドバーで **設定 → モデル** を開きます。
2. `DeepSeek` プロバイダーを追加し、公式 API キーを入力、ベース URL を `https://api.deepseek.com`、API タイプを **OpenAI互換** に設定します。
3. **モデルリストを取得** をクリックし、**DeepSeek V4 Pro** を追加して有効化します。
4. **設定を保存** をクリックしてチャット画面へ戻り、そのモデルを選択します。

各項目の詳細は [モデルと LLM パラメータ設定](./api-config) を参照してください。

出力特性を調整したい場合は、追加済みモデル右側の歯車アイコンをクリックして Temperature・Top-p・Max Tokens・Reasoning Effort を設定し、**確認 → 設定を保存** をクリックします。デフォルトでは Max Tokens は `8192`、Reasoning Effort は `medium` です。

## 4. 最初のタスクを実行する

入力欄で **Agent** モードを選択し、次のプロンプトを試してみてください：

```text
現在の文書を読み込み、既存のスタイルを保ったまま構成の分かりやすい要約を追記してください。
```

文書の変更が発生すると、アドインはネイティブの変更履歴（Track Changes）として保留中の変更を表示します。緑色の **承諾** ボタンで現在の文書の AI 変更を反映し、赤色の **却下** ボタンで変更を取り消して元の内容に戻せます。

## 5. その他の設定へ進む

- [プロンプトの書き方](./how-to-ask)
- [機能・ボタン説明](./features)
- [パーソナライズ設定](./personalization)
- [サードパーティ MCP サーバー](./mcp)
- [外部 Agent 用ドキュメント MCP サーバー](./mcp-server)：Codex などの外部クライアントから文書ツールを呼び出す
- [スキル（Skill）設定](./skills)
- [プラグイン管理](./plugins)：OCR やカスタム Python プラグインをインストール
