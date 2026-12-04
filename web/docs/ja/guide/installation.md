# インストール方法

WordAgent（文策AI）は Windows・Linux・macOS に対応しています。一般ユーザーにはプラットフォーム別インストーラーまたはポータブル版アーカイブをおすすめします。開発者はソースコードから直接起動できます。

## 方法 1：インストーラーで導入（推奨）

### 1. リリース版をダウンロード

[GitHub Releases](https://github.com/visresearch/WordAgent/releases) にアクセスし、お使いの OS とアーキテクチャに合うファイルをダウンロードしてください：

| OS | 推奨ファイル | 説明 |
|---|---|---|
| Windows 10/11 x86_64 | `wence_ai-windows-x86_64-installer.exe` | Windows インストールウィザード |
| Ubuntu 22.04 / Debian x86_64 | `wence_ai-linux-x86_64.deb` | Debian パッケージ |
| macOS 10.15 以降 Apple Silicon | `wence_ai-macos-arm64.dmg` | macOS ディスクイメージ |

現在の macOS リリースパッケージは ARM64（Apple Silicon / M シリーズ）専用です。Intel Mac をお使いの場合はソースコードから実行するか、対応ビルドをお待ちください。

### 2. アプリをインストール

**Windows**

`wence_ai-windows-x86_64-installer.exe` をダブルクリックし、画面の案内に従ってインストールします。

**Linux**

ダウンロードしたディレクトリで次を実行します：

```bash
sudo dpkg -i ./wence_ai-linux-x86_64.deb
```

依存パッケージ不足が表示された場合は、続けて次を実行します：

```bash
sudo apt-get install -f
```

**macOS**

1. `wence_ai-macos-arm64.dmg` をダブルクリックして開きます。
2. **WenCe AI.app** を **Applications** フォルダへドラッグします。
3. 「アプリケーション」フォルダから WenCe AI を起動します。

本アプリは Mac App Store 外で配布されているため、初回起動時に macOS がブロックする場合があります。Finder でアプリを右クリックして **開く** を選択してください。それでも開けない場合は **システム設定 → プライバシーとセキュリティ** から GitHub Release 由来アプリの起動を許可してください。

### 3. 起動してアドインを導入

**WenCe AI / 文策AI** デスクトップアプリを起動するとローカルバックエンドが立ち上がり、WPS Word と Microsoft Word のアドイン導入画面を利用できます。

- WPS ユーザー：[WPS Word アドインのインストール](./wps-plugin)
- Microsoft Word ユーザー：[Microsoft Word アドインの起動](./msword-plugin)

アドインが表示されたら、[モデルと LLM パラメータ設定](./api-config) に従って DeepSeek V4 Pro などのモデルを追加してください。

## 方法 2：ポータブル版アーカイブ（インストール不要）

[GitHub Releases](https://github.com/visresearch/WordAgent/releases) からフルアーカイブをダウンロードします：

| OS | ファイル |
|---|---|
| Windows 10/11 x86_64 | `wence_ai-windows-x86_64-full.zip` |
| Ubuntu 22.04 x86_64 | `wence_ai-linux-x86_64-full.zip` |
| macOS 10.15 以降 Apple Silicon | `wence_ai-macos-arm64-app.zip` |

Windows / Linux は展開後のフォルダ内にある `wence_ai` を実行します。macOS は展開した **WenCe AI.app** を「アプリケーション」フォルダに移動してから起動してください（警告が出た場合は上記 macOS の手順で許可します）。

::: warning ZIP アーカイブ内から直接実行しないでください
必ずすべて展開し、固定のディレクトリに配置してから実行してください。そうしないと同梱アドインや Skill などのリソースを正しく読み込めません。
:::

## 方法 3：ソースコードからローカル起動

### 必要な環境

| 依存ツール | バージョン / プラットフォーム |
|---|---|
| Node.js | 22.12.0 |
| pnpm | 9 または互換バージョン |
| wpsjs | 2.2.3（WPS アドインのビルド時のみ必要） |
| Python | 3.11.14 |
| OS | Windows 10/11、Ubuntu 22.04、または macOS 10.15 以降 |

### 1. フロントエンドアドインをビルド

WPS Word アドイン：

```bash
cd frontend/wps_word_plugin
pnpm install
pnpm build
```

Microsoft Word アドイン：

```bash
cd frontend/microsoft_word_plugin
pnpm install
pnpm build
```

### 2. バックエンドを起動

```bash
cd backend
uv venv --python 3.11.14
uv sync
uv run python main.py
```

`uv run` はプロジェクトの仮想環境を自動使用するため、手動での `.venv` 有効化は通常不要です。

### 3. 配布パッケージをビルド（任意）

まず共通の PyInstaller アプリディレクトリを生成します：

```bash
cd backend
uv run pyinstaller ../packaging/pyinstaller/package.spec --clean --noconfirm
```

続いて各 OS 用のパッケージスクリプトを実行します：

```bash
# Linux .deb
bash packaging/linux/build-deb.sh

# macOS .app.zip および .dmg
bash packaging/darwin/build-packages.sh
```

Windows インストーラーは PowerShell で実行します：

```powershell
.\packaging\windows\build-installer.ps1
```

## 次のステップ

インストールが完了したら、[クイックスタート](./quick-start) または [モデルと LLM パラメータ設定](./api-config) へ進んでください。
