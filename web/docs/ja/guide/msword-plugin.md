# Microsoft Word アドインの起動

## 前提条件

- [WordAgent のインストール](./installation) を完了していること。
- Microsoft Word デスクトップ版、または [Word for the web](https://word.cloud.microsoft/) が利用できること。
- **WordApi 1.6 以降** が必要です（Windows デスクトップ版は LTSC 2024 以降、Microsoft 365 / Word for the web も同要件を満たす必要があります）。

Microsoft Word アドインは HTTPS 経由でローカルの WordAgent バックエンドと通信します。利用中は WordAgent 本体と HTTPS サービスを起動したままにしてください。

## 1. HTTPS サービスを起動して証明書を信頼する

WordAgent デスクトップアプリを開き、**Officeアドイン** ページへ移動します：

1. **証明書をインストール** をクリックします。
2. **HTTPSサービスを開始** をクリックします。
3. **ブラウザで開く** をクリックし、セキュリティ警告なしでローカルページが開くことを確認します。

![Office アドイン設定画面](/MSoffice_pyQt.png)

Windows では証明書インポートウィザードで証明書を「信頼されたルート証明機関」ストアに配置してください：

<div style="display:flex; gap:12px; flex-wrap:nowrap; align-items:flex-start;">
  <img src="/cert1.png" alt="証明書インストール手順 1" style="flex:1 1 0; min-width:0; max-width:100%; height:auto;" />
  <img src="/cert2.png" alt="証明書インストール手順 2" style="flex:1 1 0; min-width:0; max-width:100%; height:auto;" />
</div>

![証明書インストール手順 3](/cert3.png)

macOS では証明書をクリックすると「キーチェーンアクセス」が開きます。証明書をログインキーチェーンに追加し、「信頼」セクションで「この証明書を使用するとき」を「常に信頼」に設定した後、Word を再起動してください。

## 2. `manifest.xml` をダウンロードする

同じページで **manifest.xmlをダウンロード** をクリックしてローカルに保存します。以降は利用環境（Word for the web / Windows デスクトップ版 / macOS デスクトップ版）に合わせて手順を進めてください。

## 3. Word for the web

1. [Word for the web](https://word.cloud.microsoft/) を開き、Microsoft 365 にサインインします。
2. **ホーム → アドイン → その他のアドイン → マイアドイン → マイアドインの管理 → マイアドインのアップロード** の順に進みます。
3. 先ほどダウンロードした `manifest.xml` をアップロードします。
4. サイドバーがすぐ表示されない場合は、Word のページを再読み込みしてください。

![Word for the web へのアップロード](/MSoffice_web.png)

## 4. Windows デスクトップ版

1. `manifest.xml` を専用の空フォルダに入れます。
2. フォルダの **プロパティ → 共有 → 共有** で `Everyone` を追加し、表示されたネットワークパスをメモします。

![共有フォルダ設定](/share_folder.png)

3. Word を開き、**ファイル → オプション → トラストセンター → トラストセンターの設定 → 信頼されたアドインカタログ** へ進みます。
4. 先ほどのネットワークパスを追加し、「メニューに表示する」にチェックを入れて Word を再起動します。

![信頼されたアドインカタログ](/trusted_center.png)

5. リボンに「開発ツール」タブがない場合は、**ファイル → オプション → リボンのユーザー設定** で有効にしてください。

![リボンのユーザー設定](/custom_ribbon.png)

6. **開発ツール → アドイン → 共有フォルダ → WenCe AI Assistant** を開きます。

![共有フォルダからアドインを読み込む](/load_addin.png)

## 5. macOS デスクトップ版

1. Microsoft Word を完全に終了します。
2. ターミナルで Word のサイドロード用フォルダを作成します：

```bash
mkdir -p ~/Library/Containers/com.microsoft.Word/Data/Documents/wef
```

3. ダウンロードした `manifest.xml` をそのフォルダへコピーします（ダウンロードフォルダにある場合の例）：

```bash
cp ~/Downloads/manifest.xml ~/Library/Containers/com.microsoft.Word/Data/Documents/wef/manifest.xml
```

4. Word を再起動し、**挿入 / ホーム → アドイン → マイアドイン** から **WenCe AI Assistant** を起動します。

アドインが表示されない場合は、ファイル名とコピー先パスが正しいか、コピー時に Word が完全に終了していたかを確認してください。

## 6. 利用を開始する

アドインが表示されたら、[モデルと LLM パラメータ設定](./api-config) へ進み、DeepSeek V4 Pro などのモデルを設定してください。
