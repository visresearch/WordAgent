STRINGS = {
    "app": {"name": "WenCe AI"},
    "tray": {"show": "表示", "quit": "終了", "tooltip": "WenCe AI"},
    "nav": {
        "settings": "設定",
        "home": "ホーム",
        "dashboard": "ダッシュボード",
        "wps": "WPSアドイン",
        "office": "Officeアドイン",
        "mcp": "MCPサーバー",
        "console": "コンソール",
    },
    "settings": {
        "updates": "アップデート",
        "checkUpdates": "更新を確認",
        "installLatest": "最新版に更新",
        "appearance": "外観",
        "theme": "テーマ",
        "system": "システムに従う",
        "light": "ライト",
        "dark": "ダーク",
        "window": "ウィンドウとターミナル",
        "startup": "ログイン時に起動",
        "closeToTray": "閉じるときにトレイに最小化",
        "startupError": "自動起動の設定を変更できませんでした",
    },
    "updater": {
        "title": "{tag} に更新",
        "checking": "リリースを確認中…",
        "downloading": "更新をダウンロード中…",
        "preparing": "インストールを準備中…",
        "installing": "インストール後に自動で再起動します…",
        "cancel": "更新をキャンセル",
        "cancelling": "キャンセル中…",
        "failed": "更新に失敗しました",
        "busy": "別の更新が進行中です。",
        "source": "自動更新はパッケージ版のデスクトップアプリで利用できます。",
    },
    "home": {
        "subtitle": "戦略的な執筆、よりスマートな表現",
        "status": {
            "runningChecking": "バックエンド実行中（更新確認中）",
            "runningNoUpdateInfo": "バックエンド実行中（更新情報を取得できません）",
            "runningLatest": "バックエンド実行中（最新です）",
            "newVersion": "新しいバージョン {tag} があります",
            "updateFailed": "更新確認に失敗しました",
        },
        "version": {"current": "現在のバージョン: {version}", "unknown": "不明"},
        "update": {
            "checking": "更新を確認中...",
            "failed": "更新確認に失敗しました",
            "latest": "最新です",
            "new": "新しいバージョン: {tag}",
        },
        "button": {
            "github": "GitHub",
            "website": "ウェブサイトドキュメント",
            "updateNow": "今すぐ更新",
        },
        "cards": {
            "crossPlatform": {
                "title": "クロスプラットフォーム",
                "desc": "WPSとMicrosoft Word向けに構築、WindowsとLinuxをサポートし、AI執筆支援の敷居を下げます。",
            },
            "richText": {
                "title": "ネイティブリッチテキスト",
                "desc": "エージェントはWord文書構造を理解し、見出し、本文、太字、フォント、インデント、行間などをサポートします。",
            },
            "workflow": {
                "title": "ツールベースのワークフロー",
                "desc": "ドキュメントツール、MCP、Skillsを活用して長文執筆、調査、複雑な編集を完了します。",
            },
            "open": {
                "title": "オープン＆フレキシブル",
                "desc": "カスタムAPIやローカルサービスをサポート、主流のLLMプロバイダーと互換性があります。",
            },
        },
        "infobar": {
            "newVersion": {
                "title": "新しいバージョンが利用可能",
                "content": "ホーム画面から {tag} に更新できます。",
            }
        },
    },
    "dashboard": {
        "title": "トークン使用量ダッシュボード",
        "subtitle": "最近のWenCe AIトークン使用量統計",
        "period": {"today": "今日", "7d": "7日間"},
        "metrics": {
            "inputTokens": "未キャッシュの入力",
            "outputTokens": "出力トークン",
            "cachedTokens": "キャッシュ済みの入力",
            "cacheHitRate": "キャッシュヒット率",
        },
        "chart": {
            "dailyTotal": "日別合計",
            "daily": "トークン · 日別",
            "hourly": "トークン · 時間別",
            "empty": "トークン使用量データがありません",
        },
        "status": {
            "loading": "読み込み中...",
            "hover": "詳細はチャートにホバーしてください",
            "empty": "使用記録がありません",
            "failed": "データの読み込みに失敗しました。再試行してください",
            "invalid": "無効なトークン使用量データ形式",
        },
    },
    "console": {
        "title": "コンソール",
        "buttons": {"logDir": "ログフォルダ", "clear": "クリア", "bottom": "下部へ"},
        "hint": "アプリ実行中のすべてのログ出力を表示します",
        "tooltips": {"logDir": "ログフォルダを開く", "clear": "ログをクリア", "bottom": "下部へスクロール"},
        "error": {"openLogDir": "ログフォルダを開けませんでした"},
    },
    "wps": {
        "title": "WPS Wordアドイン",
        "subtitle": "WPS Officeアドインのインストールを管理",
        "configTitle": "WPSアドイン設定",
        "refresh": "更新",
        "columns": {"name": "アドイン名", "manage": "管理", "status": "状態"},
        "actions": {"enable": "インストール", "disable": "削除", "choose": "更新 / 削除", "update": "更新"},
        "status": {
            "configured": "設定済み",
            "notInstalled": "未導入",
            "checking": "確認中",
            "valid": "正常",
            "invalid": "無効",
            "timeout": "時間切れ",
            "disconnected": "未接続",
        },
        "mac": {
            "install": "サードパーティ製 WPS アドイン「{name}」を信頼してインストールしますか？",
            "remove": "WPS アドイン「{name}」を削除しますか？",
            "trust": "WPS のインストールサービスを利用できないため、文策AI が次の URL を WPS の publish.xml に登録します。このアドインは文書の読み取りと編集ができます。信頼できる URL か確認してください。\n\n{url}",
            "uninstall": "文策AI が WPS の publish.xml からこのアドインを削除します。",
            "confirm": "信頼してインストール",
        },
        "messages": {
            "macWaiting": "WPS に接続中です。WPS または文策AI の画面で操作を確認してください。",
            "macLocal": "WPS のインストールサービスに接続できません。「管理」列のボタンから文策AI で確認して、ローカルの WPS 設定を変更できます。",
            "macRestart": "設定を保存しました。文策AI を起動したまま文書を保存し、⌘Q で WPS を完全に終了してから開き直してください。",
            "macStartWps": "WPS のデータフォルダーが見つかりません。WPS Office をインストールして一度起動し、「更新」をクリックしてください。",
            "macConfigError": "WPS の publish.xml を読み込むか保存することができません。形式とアクセス権を確認してから更新してください。",
            "checking": "WPSアドインを確認中…",
            "waiting": "WPSに接続中です。WPSの確認画面で操作を確定してください。",
            "disconnected": "WPSローカルサービスに接続できません。WPS Officeのインストールを確認するか、インストールボタンでサービスを起動してください。",
            "success": "設定が完了しました",
            "incomplete": "設定が完了していません",
            "checkConfirmation": "WPSで操作を確認し、状態を更新してから再試行してください。",
        },
    },
    "office": {
        "title": "Microsoft Wordアドイン",
        "subtitle": "Microsoft WordのWeb版とデスクトップ版アドインのインストールを管理",
        "mac": {
            "usage": (
                "1. HTTPS サービスは自動的に起動します。「証明書をインストール」をクリックし、macOS の確認画面で許可してください。現在のユーザーに限り、localhost の SSL 接続を信頼します。<br/>"
                "2. 信頼を確認後、「ブラウザで開く」をクリックし、証明書の警告が出ないことを確認します。<br/>"
                "3. manifest.xml をダウンロードします。Mac 版 Word は完全に終了し、以下のフォルダにファイルを保存してから再起動します。<br/>"
                "~/Library/Containers/com.microsoft.Word/Data/Documents/wef/<br/><br/>"
                "<a href='https://word.cloud.microsoft/'>Web 版 Word</a> では「個人用アドイン」から manifest.xml をアップロードします。"
            ),
            "checking": "macOS で localhost 証明書の信頼状態を確認中…",
            "installing": "証明書をインストールして検証しています。macOS の確認画面が表示されたら許可してください。",
            "untrusted": "macOS はこの証明書をまだ信頼していません。「証明書をインストール」をクリックしてください。",
            "trusted": "macOS で localhost 証明書の信頼を確認しました。Word が開いている場合は完全に終了し、再起動してください。",
            "failed": "証明書の検証に失敗しました。HTTPS サービスを再起動し、再度インストールしてください。必要に応じてキーチェーンアクセスで証明書と SSL の信頼設定を確認してください。\n{path}",
        },
        "usage": (
            "証明書のインストール:<br/>"
            "1. 「HTTPSサービスを開始」が実行されていることを確認してください。（このページを開くと自動的に開始されます）<br/>"
            "2. 「証明書をインストール」をクリックし、システムダイアログで：証明書のインストール -> ローカルコンピュータ -> すべての証明書を次のストアに配置 -> 参照 -> 信頼されたルート証明機関、その後確定します。<br/>"
            "3. 「ブラウザで開く」をクリックし、セキュリティ警告が表示されなければ証明書のインストールは成功です。それ以外の場合は、バックエンドサービスを再起動して再度試してください。それでも警告が表示される場合は、手動でインストールするか、作者にお問い合わせください。<br/><br/>"
            "Web版の使用方法:<br/>"
            "1. <a href='https://word.cloud.microsoft/'>https://word.cloud.microsoft/</a> を開き、Word for the webに入ります。<br/>"
            "2. 移動：ホーム -> アドイン -> その他のアドイン -> マイアドイン -> マイアドインの管理 -> マイアドインのアップロード<br/>"
            "3. ダウンロードしたmanifest.xmlをアップロードします。アドインパネルが表示されない場合は更新してください。<br/><br/>"
            "デスクトップ版の使用方法:<br/>"
            "1. 「manifest.xmlをダウンロード」をクリックし、空のフォルダに保存します。<br/>"
            "2. フォルダを右クリック -> プロパティ -> 共有 -> 共有 -> 全員 -> 共有し、ネットワークパスをメモします。<br/>"
            "3. Microsoft Wordを開きます：ファイル -> オプション -> トラストセンター -> トラストセンターの設定 -> 信頼されたアドインカタログ、ネットワークパスを入力してカタログを追加し、Wordを再起動します。<br/>"
            "4. パネルが表示されない場合：ファイル -> オプション -> リボンのユーザー設定で、開発ツールをメインタブに追加します。Wordの「開発ツール」タブをクリックし、アドイン -> 共有フォルダ -> WenCe AI Assistantを選択します。<br/><br/>"
            "【詳細ガイド: <a href='https://visresearch.github.io/WordAgent/'>https://visresearch.github.io/WordAgent/</a>】"
        ),
        "buttons": {
            "download": "manifest.xmlをダウンロード",
            "start": "HTTPSサービスを開始",
            "installCert": "証明書をインストール",
            "openBrowser": "ブラウザで開く",
            "stop": "サービスを停止",
        },
        "status": {"running": "サービス実行中 (https://{host}:{port})", "stopped": "サービスが実行されていません"},
        "infobar": {
            "downloadFailed": {
                "title": "ダウンロード失敗",
                "contentMissing": "gui/resources/manifest.xmlが見つかりません",
            },
            "downloadSuccess": {"title": "ダウンロード成功", "content": "manifest.xmlを保存しました: {path}"},
            "openBrowser": {"title": "ブラウザで開きました"},
            "openBrowserFailed": {"title": "ブラウザを開けませんでした"},
            "certOpened": {"title": "証明書ファイルを開きました", "content": "このページの指示に従ってください"},
            "certFailed": {
                "title": "証明書を開けませんでした",
                "content": "手動で見つけてインストールしてください。パス: {path}",
            },
            "serviceRunning": {"title": "お知らせ", "content": "HTTPSサービスは既に実行中です"},
            "startFailed": {
                "title": "開始に失敗しました",
                "apiNotReady": "文策 AI のバックエンドが起動していません。ターミナルのログを確認してください。",
                "contentMissingDist": "microsoft_word_plugin/distが見つかりません。先にフロントエンドをビルドしてください",
            },
            "startSuccess": {
                "title": "正常に開始しました",
                "content": "HTTPSサービスを開始しました: https://{host}:{port}",
            },
            "stopped": {"title": "停止しました", "content": "HTTPSサービスを停止しました"},
            "stopFailed": {"title": "停止に失敗しました"},
            "notRunning": {"title": "お知らせ", "content": "HTTPSサービスが実行されていません"},
        },
        "dialog": {"saveManifest": "manifest.xmlを保存", "xmlFilter": "XMLファイル (*.xml)"},
    },
    "mcp": {
        "title": "MCPサーバー",
        "subtitle": "Codexなどのクライアントから現在のWPS / Microsoft Word文書を操作できます",
        "endpoint": "接続先：{url}",
        "running": "サーバー稼働中",
        "stopped": "サーバー停止中",
        "backendUnavailable": "バックエンドはまだ準備できていません",
        "start": "起動",
        "stop": "停止",
        "startFailed": "MCPサーバーを起動できませんでした",
        "clients": "最近アクティブなクライアント（{count}）",
        "client": "{name} · {seconds}秒前にリクエスト",
        "noClients": "アクティブなクライアントはありません",
        "activityHint": "このサーバーはステートレスHTTPを使用します。リクエスト後2分間表示されますが、クライアントアプリが開いているかは正確には判定できません。文書ツールを使うにはWPS / Microsoft Wordアドインを開いてください。",
        "configTitle": "MCP JSON 設定",
    },
    "language": {
        "label": "言語",
        "english": "English",
        "chinese": "简体中文",
        "indonesian": "Bahasa Indonesia",
        "japanese": "日本語",
        "korean": "한국어",
        "vietnamese": "Tiếng Việt",
    },
    "common": {"unknownVersion": "不明なバージョン", "save": "保存", "cancel": "キャンセル"},
}
