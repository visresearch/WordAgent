STRINGS = {
    "app": {"name": "WenCe AI"},
    "tray": {"show": "Tampilkan", "quit": "Keluar WenCe AI", "tooltip": "WenCe AI"},
    "nav": {
        "settings": "Pengaturan",
        "home": "Beranda",
        "dashboard": "Dasbor",
        "wps": "Add-in WPS",
        "office": "Add-in Office",
        "mcp": "Server MCP",
        "console": "Konsol",
    },
    "settings": {
        "updates": "Pembaruan",
        "checkUpdates": "Periksa pembaruan",
        "installLatest": "Perbarui ke versi terbaru",
        "appearance": "Tampilan",
        "theme": "Mode warna",
        "system": "Ikuti sistem",
        "light": "Terang",
        "dark": "Gelap",
        "window": "Jendela dan terminal",
        "startup": "Mulai saat masuk",
        "closeToTray": "Minimalkan ke baki saat ditutup",
        "startupError": "Pengaturan mulai otomatis gagal diubah",
    },
    "updater": {
        "title": "Perbarui ke {tag}",
        "checking": "Memeriksa rilis…",
        "downloading": "Mengunduh pembaruan…",
        "preparing": "Menyiapkan instalasi…",
        "installing": "Memasang. WenCe AI akan dimulai ulang…",
        "cancel": "Batalkan pembaruan",
        "cancelling": "Membatalkan…",
        "failed": "Pembaruan gagal",
        "busy": "Pembaruan lain sedang berlangsung.",
        "source": "Pembaruan otomatis tersedia di aplikasi desktop yang dikemas.",
    },
    "home": {
        "subtitle": "Penulisan strategis, ekspresi lebih cerdas",
        "status": {
            "runningChecking": "Layanan backend berjalan (memeriksa pembaruan)",
            "runningNoUpdateInfo": "Layanan backend berjalan (tidak dapat mengambil info pembaruan)",
            "runningLatest": "Layanan backend berjalan (versi terbaru)",
            "newVersion": "Versi baru {tag} tersedia",
            "updateFailed": "Pemeriksaan pembaruan gagal",
        },
        "version": {"current": "Versi saat ini: {version}", "unknown": "Versi tidak diketahui"},
        "update": {
            "checking": "Memeriksa pembaruan...",
            "failed": "Pemeriksaan pembaruan gagal",
            "latest": "Versi terbaru",
            "new": "Versi baru: {tag}",
        },
        "button": {"github": "GitHub", "website": "Dokumentasi Situs", "updateNow": "Perbarui sekarang"},
        "cards": {
            "crossPlatform": {
                "title": "Lintas Platform",
                "desc": "Dibangun untuk WPS dan Microsoft Word, mendukung Windows dan Linux untuk bantuan penulisan AI yang mudah diakses.",
            },
            "richText": {
                "title": "Rich Text Asli",
                "desc": "Agen memahami struktur dokumen Word, mendukung judul, isi, tebal, font, indentasi, spasi baris dan lainnya.",
            },
            "workflow": {
                "title": "Alur Kerja Berbasis Alat",
                "desc": "Selesaikan penulisan panjang, riset dan pengeditan kompleks melalui alat dokumen, MCP dan Skill.",
            },
            "open": {
                "title": "Terbuka & Fleksibel",
                "desc": "Mendukung API kustom atau layanan lokal, kompatibel dengan sebagian besar penyedia LLM utama.",
            },
        },
        "infobar": {
            "newVersion": {
                "title": "Versi Baru Tersedia",
                "content": "Perbarui ke {tag} dari beranda.",
            }
        },
    },
    "dashboard": {
        "title": "Dasbor Penggunaan Token",
        "subtitle": "Statistik penggunaan token WenCe AI terbaru",
        "period": {"today": "Hari Ini", "7d": "7 Hari"},
        "metrics": {
            "inputTokens": "Input tanpa cache",
            "outputTokens": "Token output",
            "cachedTokens": "Input dari cache",
            "cacheHitRate": "Rasio Hit Cache",
        },
        "chart": {
            "dailyTotal": "Total harian",
            "daily": "Token · Per hari",
            "hourly": "Token · Per jam",
            "empty": "Tidak Ada Data Penggunaan Token",
        },
        "status": {
            "loading": "Memuat...",
            "hover": "Arahkan kursor ke grafik untuk detail",
            "empty": "Tidak ada catatan penggunaan",
            "failed": "Gagal memuat data, silakan coba lagi",
            "invalid": "Format data penggunaan token tidak valid",
        },
    },
    "console": {
        "title": "Konsol",
        "buttons": {"logDir": "Folder Log", "clear": "Bersihkan", "bottom": "Bawah"},
        "hint": "Menampilkan semua output log selama runtime aplikasi",
        "tooltips": {"logDir": "Buka folder log", "clear": "Bersihkan log", "bottom": "Gulir ke bawah"},
        "error": {"openLogDir": "Gagal membuka folder log"},
    },
    "wps": {
        "title": "Add-in WPS Word",
        "subtitle": "Kelola instalasi add-in WPS Office",
        "configTitle": "Konfigurasi add-in WPS",
        "refresh": "Muat ulang",
        "columns": {"name": "Nama add-in", "manage": "Kelola", "status": "Status"},
        "actions": {"enable": "Instal", "disable": "Hapus", "choose": "Perbarui / Hapus", "update": "Perbarui"},
        "status": {
            "configured": "Dikonfigurasi",
            "notInstalled": "Belum diinstal",
            "checking": "Memeriksa",
            "valid": "Valid",
            "invalid": "Tidak valid",
            "timeout": "Timeout",
            "disconnected": "Terputus",
        },
        "mac": {
            "install": "Percayai dan instal add-in WPS pihak ketiga “{name}”?",
            "remove": "Hapus add-in WPS “{name}”?",
            "trust": "Layanan instalasi WPS tidak tersedia. WenCe AI akan menambahkan alamat berikut ke publish.xml milik WPS. Add-in ini dapat membaca dan mengedit dokumen. Lanjutkan hanya jika Anda memercayai alamat ini.\n\n{url}",
            "uninstall": "WenCe AI akan menghapus add-in ini dari publish.xml milik WPS.",
            "confirm": "Percayai dan instal",
        },
        "messages": {
            "macWaiting": "Menghubungi WPS. Konfirmasikan tindakan di WPS atau WenCe AI.",
            "macLocal": "Layanan instalasi WPS tidak tersedia. Gunakan tombol di kolom Kelola untuk mengonfirmasi perubahan pengaturan WPS lokal di WenCe AI.",
            "macRestart": "Pengaturan disimpan. Biarkan WenCe AI berjalan, simpan dokumen, tutup WPS sepenuhnya dengan ⌘Q, lalu buka kembali.",
            "macStartWps": "Folder data WPS tidak ditemukan. Instal dan buka WPS Office sekali, lalu klik Muat ulang.",
            "macConfigError": "Tidak dapat membaca atau menyimpan publish.xml milik WPS. Periksa format dan izin berkas, lalu muat ulang.",
            "checking": "Membaca add-in WPS…",
            "waiting": "Menghubungi WPS. Konfirmasikan operasi di jendela WPS.",
            "disconnected": "Layanan lokal WPS tidak tersedia. Pastikan WPS Office terinstal atau klik Instal untuk memulai layanan.",
            "success": "Konfigurasi berhasil",
            "incomplete": "Konfigurasi belum selesai",
            "checkConfirmation": "Konfirmasikan instalasi atau penghapusan di WPS dan muat ulang status sebelum mencoba lagi.",
        },
    },
    "office": {
        "title": "Add-in Microsoft Word",
        "subtitle": "Kelola instalasi add-in Microsoft Word web dan desktop",
        "mac": {
            "usage": (
                "1. Layanan HTTPS berjalan otomatis. Klik Instal Sertifikat dan setujui permintaan macOS. Kepercayaan SSL hanya berlaku untuk localhost dan akun Anda.<br/>"
                "2. Setelah sertifikat dipercaya, klik Buka di Browser dan pastikan tidak ada peringatan sertifikat.<br/>"
                "3. Unduh manifest.xml. Untuk Word di Mac, tutup Word sepenuhnya, simpan file di folder berikut lalu buka kembali Word.<br/>"
                "~/Library/Containers/com.microsoft.Word/Data/Documents/wef/<br/><br/>"
                "Untuk <a href='https://word.cloud.microsoft/'>Word di web</a>, unggah manifest.xml melalui Add-in Saya."
            ),
            "checking": "Memeriksa kepercayaan sertifikat localhost di macOS…",
            "installing": "Memasang dan memverifikasi sertifikat. Setujui permintaan macOS jika muncul.",
            "untrusted": "macOS belum memercayai sertifikat ini. Klik Instal Sertifikat.",
            "trusted": "macOS memercayai sertifikat localhost. Jika Word sedang terbuka, tutup sepenuhnya lalu buka kembali.",
            "failed": "Verifikasi sertifikat gagal. Mulai ulang layanan HTTPS dan coba instal lagi. Jika perlu, periksa sertifikat dan kepercayaan SSL di Akses Rantai Kunci.\n{path}",
        },
        "usage": (
            "Instal sertifikat:<br/>"
            '1. Pastikan "Mulai Layanan HTTPS" berjalan. (Otomatis dimulai saat membuka halaman ini)<br/>'
            '2. Klik "Instal Sertifikat", lalu di dialog sistem: Instal Sertifikat -&gt; Mesin Lokal -&gt; Tempatkan semua sertifikat di penyimpanan berikut -&gt; Jelajahi -&gt; Otoritas Sertifikasi Root Tepercaya, lalu konfirmasi.<br/>'
            '3. Klik "Buka di Browser", jika tidak ada peringatan keamanan, sertifikat terpasang; jika masih ada peringatan, restart backend dan coba lagi. Jika masih gagal, instal manual atau hubungi penulis.<br/><br/>'
            "Versi web:<br/>"
            "1. Buka <a href='https://word.cloud.microsoft/'>https://word.cloud.microsoft/</a> dan masuk ke Word untuk web.<br/>"
            "2. Buka: Beranda -&gt; Add-in -&gt; Add-in Lainnya -&gt; Add-in Saya -&gt; Kelola Add-in Saya -&gt; Unggah Add-in Saya<br/>"
            "3. Unggah manifest.xml yang diunduh. Refresh jika panel add-in tidak muncul.<br/><br/>"
            "Versi desktop:<br/>"
            '1. Klik "Unduh manifest.xml" dan simpan ke folder kosong.<br/>'
            "2. Klik kanan folder -&gt; Properti -&gt; Berbagi -&gt; Bagikan -&gt; Everyone -&gt; Bagikan dan catat jalur jaringan.<br/>"
            "3. Buka Microsoft Word: File -&gt; Opsi -&gt; Pusat Kepercayaan -&gt; Pengaturan Pusat Kepercayaan -&gt; Katalog Add-in Tepercaya, masukkan jalur jaringan dan Tambah Katalog, restart Word.<br/>"
            "4. Jika panel tidak muncul: File -&gt; Opsi -&gt; Sesuaikan Pita, tambahkan Pengembang ke Tab Utama. Klik Pengembang -&gt; Add-in -&gt; Folder Bersama -&gt; Asisten WenCe AI.<br/><br/>"
            "【Panduan detail: <a href='https://visresearch.github.io/WordAgent/'>https://visresearch.github.io/WordAgent/</a>】"
        ),
        "buttons": {
            "download": "Unduh manifest.xml",
            "start": "Mulai Layanan HTTPS",
            "installCert": "Instal Sertifikat",
            "openBrowser": "Buka di Browser",
            "stop": "Hentikan Layanan",
        },
        "status": {
            "running": "Status layanan: Berjalan (https://{host}:{port})",
            "stopped": "Status layanan: Tidak berjalan",
        },
        "infobar": {
            "downloadFailed": {"title": "Gagal Unduh", "contentMissing": "gui/resources/manifest.xml tidak ditemukan"},
            "downloadSuccess": {"title": "Berhasil Diunduh", "content": "manifest.xml disimpan ke: {path}"},
            "openBrowser": {"title": "Dibuka di Browser"},
            "openBrowserFailed": {"title": "Gagal Membuka Browser"},
            "certOpened": {"title": "File Sertifikat Dibuka", "content": "Silakan ikuti petunjuk di halaman ini"},
            "certFailed": {"title": "Gagal membuka sertifikat, silakan cari dan instal manual, jalur: {path}"},
            "serviceRunning": {"title": "Pemberitahuan", "content": "Layanan HTTPS sudah berjalan"},
            "startFailed": {
                "title": "Gagal Memulai",
                "apiNotReady": "Backend WenCe AI belum siap. Periksa log terminal.",
                "contentMissingDist": "microsoft_word_plugin/dist tidak ditemukan, silakan build frontend terlebih dahulu",
            },
            "startSuccess": {"title": "Berhasil Dimulai", "content": "Layanan HTTPS dimulai: https://{host}:{port}"},
            "stopped": {"title": "Dihentikan", "content": "Layanan HTTPS dihentikan"},
            "stopFailed": {"title": "Gagal Menghentikan"},
            "notRunning": {"title": "Pemberitahuan", "content": "Layanan HTTPS tidak berjalan"},
        },
        "dialog": {"saveManifest": "Simpan manifest.xml", "xmlFilter": "File XML (*.xml)"},
    },
    "mcp": {
        "title": "Server MCP",
        "subtitle": "Izinkan klien seperti Codex memakai alat dokumen WPS / Microsoft Word yang sedang dibuka",
        "endpoint": "Alamat koneksi: {url}",
        "running": "Server berjalan",
        "stopped": "Server berhenti",
        "backendUnavailable": "Layanan backend belum siap",
        "start": "Jalankan",
        "stop": "Hentikan",
        "startFailed": "Gagal menjalankan server MCP",
        "clients": "Klien aktif baru-baru ini ({count})",
        "client": "{name} · permintaan {seconds} detik lalu",
        "noClients": "Belum ada klien aktif",
        "activityHint": "Server ini memakai HTTP stateless. Klien ditampilkan selama 2 menit setelah permintaan; status aplikasi klien tidak dapat diketahui secara tepat. Buka panel add-in WPS / Microsoft Word untuk memakai alat dokumen.",
        "configTitle": "Konfigurasi JSON MCP",
    },
    "language": {
        "label": "Bahasa",
        "english": "English",
        "chinese": "简体中文",
        "indonesian": "Bahasa Indonesia",
        "japanese": "Bahasa Jepang",
        "korean": "Bahasa Korea",
        "vietnamese": "Bahasa Vietnam",
    },
    "common": {"unknownVersion": "Versi tidak diketahui", "save": "Simpan", "cancel": "Batal"},
}
