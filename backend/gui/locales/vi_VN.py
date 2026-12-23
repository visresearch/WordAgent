STRINGS = {
    "app": {"name": "WenCe AI"},
    "tray": {"show": "Hiện", "quit": "Thoát", "tooltip": "WenCe AI"},
    "nav": {
        "settings": "Cài đặt",
        "home": "Trang chủ",
        "dashboard": "Bảng điều khiển",
        "wps": "Tiện ích WPS",
        "office": "Tiện ích Office",
        "mcp": "Máy chủ MCP",
        "console": "Bảng điều khiển",
    },
    "settings": {
        "updates": "Cập nhật",
        "checkUpdates": "Kiểm tra cập nhật",
        "installLatest": "Cập nhật lên phiên bản mới nhất",
        "appearance": "Giao diện",
        "theme": "Chế độ màu",
        "system": "Theo hệ thống",
        "light": "Sáng",
        "dark": "Tối",
        "window": "Cửa sổ và thiết bị đầu cuối",
        "startup": "Khởi động khi đăng nhập",
        "closeToTray": "Thu nhỏ vào khay khi đóng",
        "startupError": "Không thể thay đổi cài đặt tự khởi động",
    },
    "updater": {
        "title": "Cập nhật lên {tag}",
        "checking": "Đang kiểm tra bản phát hành…",
        "downloading": "Đang tải bản cập nhật…",
        "preparing": "Đang chuẩn bị cài đặt…",
        "installing": "Đang cài đặt. WenCe AI sẽ tự khởi động lại…",
        "cancel": "Hủy cập nhật",
        "cancelling": "Đang hủy…",
        "failed": "Cập nhật thất bại",
        "busy": "Một bản cập nhật khác đang chạy.",
        "source": "Cập nhật tự động áp dụng cho ứng dụng máy tính đã đóng gói.",
    },
    "home": {
        "subtitle": "Viết chiến lược, diễn đạt thông minh hơn",
        "status": {
            "runningChecking": "Backend đang chạy (đang kiểm tra cập nhật)",
            "runningNoUpdateInfo": "Backend đang chạy (không thể lấy thông tin cập nhật)",
            "runningLatest": "Backend đang chạy (đã là phiên bản mới nhất)",
            "newVersion": "Đã có phiên bản {tag}",
            "updateFailed": "Kiểm tra cập nhật thất bại",
        },
        "version": {"current": "Phiên bản hiện tại: {version}", "unknown": "Không xác định"},
        "update": {
            "checking": "Đang kiểm tra cập nhật...",
            "failed": "Kiểm tra cập nhật thất bại",
            "latest": "Đã là phiên bản mới nhất",
            "new": "Phiên bản mới: {tag}",
        },
        "button": {"github": "GitHub", "website": "Tài liệu trang web", "updateNow": "Cập nhật ngay"},
        "cards": {
            "crossPlatform": {
                "title": "Đa nền tảng",
                "desc": "Được xây dựng cho WPS và Microsoft Word, hỗ trợ Windows và Linux để hỗ trợ viết AI dễ tiếp cận.",
            },
            "richText": {
                "title": "Văn bản phong phú gốc",
                "desc": "Agent hiểu cấu trúc tài liệu Word, hỗ trợ tiêu đề, nội dung, đậm, phông chữ, thụt lề, khoảng cách dòng và hơn thế nữa.",
            },
            "workflow": {
                "title": "Quy trình làm việc dựa trên công cụ",
                "desc": "Hoàn thành viết dài, nghiên cứu và chỉnh sửa phức tạp thông qua công cụ tài liệu, MCP và Skills.",
            },
            "open": {
                "title": "Mở & Linh hoạt",
                "desc": "Hỗ trợ API tùy chỉnh hoặc dịch vụ cục bộ, tương thích với hầu hết các nhà cung cấp LLM phổ biến.",
            },
        },
        "infobar": {
            "newVersion": {
                "title": "Phiên bản mới có sẵn",
                "content": "Cập nhật lên {tag} từ trang chủ.",
            }
        },
    },
    "dashboard": {
        "title": "Bảng điều khiển sử dụng token",
        "subtitle": "Thống kê sử dụng token WenCe AI gần đây",
        "period": {"today": "Hôm nay", "7d": "7 ngày"},
        "metrics": {
            "inputTokens": "Đầu vào chưa lưu đệm",
            "outputTokens": "Token đầu ra",
            "cachedTokens": "Đầu vào từ bộ nhớ đệm",
            "cacheHitRate": "Tỷ lệ bộ nhớ đệm",
        },
        "chart": {
            "dailyTotal": "Tổng theo ngày",
            "daily": "Token · Theo ngày",
            "hourly": "Token · Theo giờ",
            "empty": "Không có dữ liệu sử dụng token",
        },
        "status": {
            "loading": "Đang tải...",
            "hover": "Di chuột vào biểu đồ để xem chi tiết",
            "empty": "Không có bản ghi sử dụng",
            "failed": "Không thể tải dữ liệu, vui lòng thử lại",
            "invalid": "Định dạng dữ liệu sử dụng token không hợp lệ",
        },
    },
    "console": {
        "title": "Bảng điều khiển",
        "buttons": {"logDir": "Thư mục nhật ký", "clear": "Xóa", "bottom": "Cuối cùng"},
        "hint": "Hiển thị tất cả đầu ra nhật ký trong quá trình chạy ứng dụng",
        "tooltips": {"logDir": "Mở thư mục nhật ký", "clear": "Xóa nhật ký", "bottom": "Cuộn xuống cuối"},
        "error": {"openLogDir": "Không thể mở thư mục nhật ký"},
    },
    "wps": {
        "title": "Tiện ích WPS Word",
        "subtitle": "Quản lý cài đặt tiện ích WPS Office",
        "configTitle": "Cấu hình tiện ích WPS",
        "refresh": "Làm mới",
        "columns": {"name": "Tên tiện ích", "manage": "Quản lý", "status": "Trạng thái"},
        "actions": {"enable": "Cài đặt", "disable": "Gỡ cài đặt", "choose": "Cập nhật / Gỡ", "update": "Cập nhật"},
        "status": {
            "configured": "Đã cấu hình",
            "notInstalled": "Chưa cài đặt",
            "checking": "Đang kiểm tra",
            "valid": "Hợp lệ",
            "invalid": "Không hợp lệ",
            "timeout": "Hết giờ",
            "disconnected": "Mất kết nối",
        },
        "mac": {
            "install": "Tin cậy và cài đặt tiện ích WPS bên thứ ba “{name}”?",
            "remove": "Gỡ cài đặt tiện ích WPS “{name}”?",
            "trust": "Dịch vụ cài đặt WPS không khả dụng. WenCe AI sẽ thêm địa chỉ sau vào tệp publish.xml của WPS. Tiện ích này có thể đọc và chỉnh sửa tài liệu. Chỉ tiếp tục nếu bạn tin cậy địa chỉ này.\n\n{url}",
            "uninstall": "WenCe AI sẽ xóa tiện ích này khỏi tệp publish.xml của WPS.",
            "confirm": "Tin cậy và cài đặt",
        },
        "messages": {
            "macWaiting": "Đang kết nối WPS. Hãy xác nhận thao tác trong WPS hoặc WenCe AI.",
            "macLocal": "Dịch vụ cài đặt WPS không khả dụng. Dùng nút trong cột Quản lý để xác nhận thay đổi cài đặt WPS cục bộ trong WenCe AI.",
            "macRestart": "Đã lưu cài đặt. Giữ WenCe AI chạy, lưu tài liệu, nhấn ⌘Q để thoát hẳn WPS rồi mở lại.",
            "macStartWps": "Không tìm thấy thư mục dữ liệu WPS. Hãy cài đặt và mở WPS Office một lần, sau đó nhấn Làm mới.",
            "macConfigError": "Không thể đọc hoặc lưu tệp publish.xml của WPS. Kiểm tra định dạng và quyền truy cập tệp rồi nhấn Làm mới.",
            "checking": "Đang kiểm tra tiện ích WPS…",
            "waiting": "Đang kết nối WPS. Vui lòng xác nhận trong cửa sổ WPS.",
            "disconnected": "Dịch vụ WPS cục bộ chưa kết nối. Hãy kiểm tra cài đặt WPS Office hoặc nhấn Cài đặt để khởi động dịch vụ.",
            "success": "Cấu hình thành công",
            "incomplete": "Chưa hoàn tất cấu hình",
            "checkConfirmation": "Xác nhận thao tác trong WPS và làm mới trạng thái trước khi thử lại.",
        },
    },
    "office": {
        "title": "Tiện ích Microsoft Word",
        "subtitle": "Quản lý cài đặt tiện ích web và máy tính để bàn Microsoft Word",
        "mac": {
            "usage": (
                "1. Dịch vụ HTTPS tự khởi động. Nhấp Cài đặt chứng thực và cho phép khi macOS yêu cầu. Chỉ tài khoản của bạn tin cậy kết nối SSL tới localhost.<br/>"
                "2. Sau khi xác minh, nhấp Mở trong trình duyệt và kiểm tra xem có cảnh báo chứng chỉ không.<br/>"
                "3. Tải manifest.xml xuống. Với Word trên Mac, thoát hẳn Word, lưu tệp vào thư mục bên dưới rồi mở lại Word.<br/>"
                "~/Library/Containers/com.microsoft.Word/Data/Documents/wef/<br/><br/>"
                "Với <a href='https://word.cloud.microsoft/'>Word trên web</a>, tải manifest.xml lên trong Phần bổ trợ của tôi."
            ),
            "checking": "Đang kiểm tra độ tin cậy của chứng chỉ localhost trên macOS…",
            "installing": "Đang cài đặt và xác minh chứng chỉ. Hãy cho phép khi macOS yêu cầu.",
            "untrusted": "macOS chưa tin cậy chứng chỉ này. Nhấp Cài đặt chứng thực.",
            "trusted": "macOS đã tin cậy chứng chỉ localhost. Nếu Word đang mở, hãy thoát hẳn rồi mở lại.",
            "failed": "Không thể xác minh chứng chỉ. Khởi động lại dịch vụ HTTPS và thử cài đặt lại. Nếu cần, kiểm tra chứng chỉ và độ tin cậy SSL trong Truy cập chuỗi khóa.\n{path}",
        },
        "usage": (
            "Cài đặt chứng thực:<br/>"
            '1. Đảm bảo "Bắt đầu dịch vụ HTTPS" đang chạy. (Tự động bắt đầu khi bạn mở trang này)<br/>'
            '2. Nhấp vào "Cài đặt chứng thực", sau đó trong hộp thoại hệ thống: Cài đặt chứng thực -> Máy tính cục bộ -> Đặt tất cả chứng thực vào kho lưu trữ sau -> Duyệt -> Cơ quan phát hành chứng thực gốc đáng tin cậy, sau đó xác nhận.<br/>'
            '3. Nhấp vào "Mở trong trình duyệt", nếu không có cảnh báo bảo mật, chứng thực đã được cài đặt; nếu không, khởi động lại dịch vụ backend và thử lại. Nếu vẫn có cảnh báo, hãy cài đặt thủ công hoặc liên hệ tác giả.<br/><br/>'
            "Phương pháp sử dụng phiên bản web:<br/>"
            "1. Mở <a href='https://word.cloud.microsoft/'>https://word.cloud.microsoft/</a> và vào Word for the web.<br/>"
            "2. Đi đến: Trang chủ -> Tiện ích -> Tiện ích khác -> Tiện ích của tôi -> Quản lý tiện ích của tôi -> Tải tiện ích của tôi lên<br/>"
            "3. Tải lên manifest.xml đã tải xuống. Làm mới nếu bảng tiện ích không xuất hiện.<br/><br/>"
            "Phương pháp sử dụng phiên bản máy tính để bàn:<br/>"
            '1. Nhấp vào "Tải xuống manifest.xml" và lưu vào một thư mục trống.<br/>'
            "2. Nhấp chuột phải vào thư mục -> Thuộc tính -> Chia sẻ -> Chia sẻ -> Mọi người -> Chia sẻ và ghi lại đường dẫn mạng.<br/>"
            "3. Mở Microsoft Word: Tệp -> Tùy chọn -> Trung tâm tin cậy -> Cài đặt trung tâm tin cậy -> Danh mục tiện ích đáng tin cậy, nhập đường dẫn mạng và Thêm danh mục, khởi động lại Word.<br/>"
            '4. Nếu bảng không xuất hiện: Tệp -> Tùy chọn -> Tùy chỉnh băng ribbon, thêm Nhà phát triển vào tab chính. Nhấp vào tab "Nhà phát triển" của Word, Tiện ích -> Thư mục chia sẻ -> WenCe AI Assistant.<br/><br/>'
            "【Hướng dẫn chi tiết: <a href='https://visresearch.github.io/WordAgent/'>https://visresearch.github.io/WordAgent/</a>】"
        ),
        "buttons": {
            "download": "Tải xuống manifest.xml",
            "start": "Bắt đầu dịch vụ HTTPS",
            "installCert": "Cài đặt chứng thực",
            "openBrowser": "Mở trong trình duyệt",
            "stop": "Dừng dịch vụ",
        },
        "status": {"running": "Dịch vụ đang chạy (https://{host}:{port})", "stopped": "Dịch vụ không chạy"},
        "infobar": {
            "downloadFailed": {
                "title": "Tải xuống thất bại",
                "contentMissing": "Không tìm thấy gui/resources/manifest.xml",
            },
            "downloadSuccess": {"title": "Tải xuống thành công", "content": "Đã lưu manifest.xml vào: {path}"},
            "openBrowser": {"title": "Đã mở trong trình duyệt"},
            "openBrowserFailed": {"title": "Không thể mở trình duyệt"},
            "certOpened": {"title": "Đã mở tệp chứng thực", "content": "Vui lòng làm theo hướng dẫn trên trang này"},
            "certFailed": {
                "title": "Không thể mở chứng thực",
                "content": "Vui lòng tìm và cài đặt thủ công, đường dẫn: {path}",
            },
            "serviceRunning": {"title": "Thông báo", "content": "Dịch vụ HTTPS đã đang chạy"},
            "startFailed": {
                "title": "Khởi động thất bại",
                "apiNotReady": "Dịch vụ WenCe AI chưa sẵn sàng. Hãy kiểm tra nhật ký trong cửa sổ dòng lệnh.",
                "contentMissingDist": "Không tìm thấy microsoft_word_plugin/dist, vui lòng xây dựng frontend trước",
            },
            "startSuccess": {
                "title": "Khởi động thành công",
                "content": "Đã khởi động dịch vụ HTTPS: https://{host}:{port}",
            },
            "stopped": {"title": "Đã dừng", "content": "Đã dừng dịch vụ HTTPS"},
            "stopFailed": {"title": "Dừng thất bại"},
            "notRunning": {"title": "Thông báo", "content": "Dịch vụ HTTPS không chạy"},
        },
        "dialog": {"saveManifest": "Lưu manifest.xml", "xmlFilter": "Tệp XML (*.xml)"},
    },
    "mcp": {
        "title": "Máy chủ MCP",
        "subtitle": "Cho phép Codex và các ứng dụng khác dùng công cụ tài liệu WPS / Microsoft Word hiện tại",
        "endpoint": "Địa chỉ kết nối: {url}",
        "running": "Máy chủ đang chạy",
        "stopped": "Máy chủ đã dừng",
        "backendUnavailable": "Dịch vụ backend chưa sẵn sàng",
        "start": "Chạy",
        "stop": "Dừng",
        "startFailed": "Không thể khởi động máy chủ MCP",
        "clients": "Ứng dụng hoạt động gần đây ({count})",
        "client": "{name} · yêu cầu cách đây {seconds} giây",
        "noClients": "Chưa có ứng dụng hoạt động",
        "activityHint": "Máy chủ dùng HTTP không lưu trạng thái. Ứng dụng được hiển thị trong 2 phút sau mỗi yêu cầu; không thể xác định chính xác ứng dụng còn mở hay không. Hãy mở bảng tiện ích WPS / Microsoft Word để dùng công cụ tài liệu.",
        "configTitle": "Cấu hình JSON MCP",
    },
    "language": {
        "label": "Ngôn ngữ",
        "english": "English",
        "chinese": "简体中文",
        "indonesian": "Bahasa Indonesia",
        "japanese": "日本語",
        "korean": "한국어",
        "vietnamese": "Tiếng Việt",
    },
    "common": {"unknownVersion": "Không xác định", "save": "Lưu", "cancel": "Hủy"},
}
