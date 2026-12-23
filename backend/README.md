# WenCe AI 后端服务

WenCe AI 的本地后端和桌面 GUI 入口，负责启动 FastAPI 服务、加载 WPS / Microsoft Word 插件构建产物，并承接聊天、文档处理、设置、历史记录等能力。

## 项目结构

```text
backend/
├── app/                 # FastAPI 应用、API 路由、服务、数据模型
├── gui/                 # PySide6 桌面 GUI 与插件安装界面
├── evaluation/          # 评估模块
├── tests/               # pytest 测试及测试专用配置
├── wence_data/          # 本地运行数据目录，已被 git 忽略
├── main.py              # 桌面版入口：同时启动 API 和 GUI
├── pyproject.toml       # Python 依赖与工具配置
└── uv.lock              # uv 锁定文件
```

打包相关文件已经迁移到仓库根目录的 `packaging/`：

```text
packaging/
├── pyinstaller/package.spec
├── linux/build-deb.sh
└── windows/
    ├── build-installer.ps1
    └── wence_ai.iss
```

## Agent 服务分工

聊天请求从 `app/api/routes/chat.py` 进入 `app/services/agent/agent.py`。路由管理 WebSocket 和会话，主 Agent 组装模型、提示词、工具和中间件，并管理一轮请求的启动、取消和清理。

```text
app/services/
├── agent/               # context 构造输入，streaming 处理模型事件，events 编码输出
│   └── subagents/       # registry 声明角色与只读权限，runner 运行子 Agent
├── middleware/          # 模型重试、上下文压缩、工具参数校验和执行记录
├── tools/               # 向模型提供的工具、参数定义、提示词及前端回调
│   └── document_tools/  # read 读取与搜索，write 编辑，layout 排版，manage 管理文档
├── documents/           # 选区、章节、文档视图、图片和模板等文档处理逻辑
├── llm/                 # 模型配置与调用、接口兼容和 token 统计
├── memory/              # 会话、LangGraph 检查点、并发锁和长期记忆
├── integrations/        # Word HTTPS 服务、对外 MCP 服务和连接管理
├── plugins/             # 可选插件的安装和运行
├── python_sandbox/      # Python 工具的隔离执行环境
└── utils/               # 跨模块共用的标识符、配置、文本、消息和 JSON 处理
```

- 新增工具时，在 `tools/` 实现，在 `agent/tools.py` 按 Agent 和 Ask 模式注册。文档操作通过 `tools/document_tools/bridge.py` 关联请求和回执。只处理文档数据的函数放在 `documents/`。
- 主 Agent 和子 Agent 的中间件顺序由 `agent/middleware.py` 统一管理。子 Agent 只允许列出、读取和搜索文档，主 Agent 默认未注册 `run_sub_agent`。
- 跨模块复用且不依赖具体业务流程的函数放在 `utils/` 的对应模块。保持包入口轻量，避免数据库模型导入通用函数时初始化 Agent。

## 快速开始

```bash
cd backend
uv sync
uv run python main.py
```

`main.py` 会启动本地 API 服务和桌面 GUI。WPS 使用 `http://127.0.0.1:3880`。Microsoft Word 的 HTTPS 服务可以在 GUI 单独启动。

## 可选 Python 插件

WPS / Microsoft Word 设置页的“插件”面板可下载 OCR 和 PDF 插件，或输入 GitHub 仓库、插件目录链接安装自定义插件，也可查看安装日志并删除插件。插件统一使用应用现有的 `wence_data/plugins/` 目录：Windows 开发环境为 `backend/wence_data/plugins/`，打包后为可执行文件旁的 `wence_data/plugins/`，显式设置 `WENCE_DATA_DIR` 时使用该数据目录。每个插件的完整下载源码保存在 `<插件ID>/source/`，独立环境保存在 `<插件ID>/venv/`，安装信息为 `<插件ID>/plugin.json`。插件专用的 Python 本体、依赖缓存和下载临时文件分别保存在 `plugins/.python/`、`plugins/.cache/`、`plugins/.tmp/`，均不依赖 AppData 中的插件环境。删除插件会同时删除其源码和独立环境。

默认后端依赖和安装包不含 PyMuPDF、RapidOCR、OpenCV、ONNX Runtime 或 OCR 模型。PDF 文本读取由可选的 `wordagent-plugin-pdf` 提供，未安装时 `read_file` 会返回安装提示；安装后通过独立插件进程提取文字，卸载后恢复为未安装状态。仓库中的插件源码位于 `resources/plugins/`，不会打包进主程序。`app/services/agent/plugin.json` 保存可安装插件的元信息及同一 WordAgent 仓库中的 GitHub 文件夹链接；点击安装后会递归下载该文件夹并用 uv 安装。目录中的插件在发布版优先下载应用版本对应的标签，目录不存在时回退到索引指定的分支；自定义插件按用户链接指定的分支下载，仓库链接使用其默认分支。插件管理器及独立进程启动器位于 `app/services/plugins/`，随主程序提供。

自定义插件的链接必须指向包含 `pyproject.toml` 和 `.py` 源码的 Python 项目目录，并在 `[project.entry-points."wordagent.plugins"]` 中声明入口点。入口对象声明 `name`、`description`、非空 `capabilities`，实现同步 `run(capability, payload) -> dict`，可选实现 `check()`；`api_version` 可选，默认 `1`，当前仅支持 `1`。安装时会检查项目元数据、Python 3.11 环境兼容性、源码语法、入口加载、接口签名及插件自检。任一检查或依赖安装失败均保留日志、清理未完成的插件环境，不登记为已安装；只有全部通过才启用插件。插件逻辑在独立 Python 进程中执行。具体示例见 OCR 插件的 README。

## 运行测试

在 `backend/` 目录执行：

```bash
uv sync --extra dev
uv run pytest

# 只运行上下文压缩中间件测试
uv run pytest tests/test_summarization_middleware.py -v
```

`uv run python main.py` 启动应用，不收集或执行 `tests/` 中的测试；`uv run pytest` 才运行测试。文件名中的下划线无需转义。

`tests/conftest.py` 仅在 pytest 中加载：关闭测试进程的 LangSmith 追踪，防止假模型记录混入正式项目，并将测试进程的 `DEBUG` 设置为 `false`。这些配置不影响正常启动。应用中的上下文压缩属于正式功能，达到阈值才触发；追踪中出现压缩中间件节点本身不代表已经生成摘要。

## 前端构建依赖

打包前需要先构建两个前端插件，否则 PyInstaller 会找不到需要收进去的 `dist` 目录：

```bash
cd frontend/wps_word_plugin
pnpm install
pnpm build

cd ../microsoft_word_plugin
pnpm install
pnpm build
```

构建后：

- WPS 插件输出到 `frontend/wps_word_plugin/dist`，后端开发环境挂载为 `/jsplugindir/`。
- Microsoft Word 插件输出到 `frontend/microsoft_word_plugin/dist`。桌面端在 `https://localhost:3000` 提供页面和 `/api/`，聊天及 MCP 桥接使用同一端口的 WSS。请求在进程内交给同一个 FastAPI 应用。单独运行 Word 前端的 webpack 开发服务器时，开发代理会把 `/api/` 转发到 `http://127.0.0.1:3880`。

## 打包发布

先构建通用 PyInstaller 应用目录：

```bash
cd backend
uv run pyinstaller ../packaging/pyinstaller/package.spec --clean --noconfirm
```

`package.spec` 会从 `APP_VERSION` 环境变量读取版本号；GitHub Actions 的 tag 构建会自动注入版本号，并写入打包运行时 `.env`，供 GUI 和 API 展示。

通用应用目录输出在 `backend/dist/wence_ai`。平台发行包由 `packaging/` 下的脚本生成：

| 运行环境 | 打包方式 | 输出文件 |
|---------|---------|---------|
| Linux | fpm | `backend/package/wence_ai-linux-x86_64.deb` |
| Linux | full zip | `backend/package/wence_ai-linux-x86_64-full.zip` |
| Windows | Inno Setup | `backend/package/wence_ai-windows-x86_64-installer.exe` |
| Windows | full zip | `backend/package/wence_ai-windows-x86_64-full.zip` |

GitHub Actions 会自动完成前端构建、PyInstaller 构建、平台安装包构建和 release 上传。

## 代码规范

```bash
uv tool install ruff@latest

ruff check
ruff format
```

## 评估模块

详见 [evaluation/README.md](evaluation/README.md)。

## 用户澄清（ask_user）

Agent 和 Ask 模式均提供 `ask_user(question, options)`。要求存在影响结果的歧义时，模型通过
LangChain `HumanInTheLoopMiddleware` 暂停；WPS 输入框上方显示选项和自填答案。回答使用
`respond` 决策写入 `ToolMessage`，随后继续同一会话，不会把回答作为新的任务重新执行。

待回答问题保存在 SQLite Checkpointer 中，会话详情的 `pendingQuestion` 字段用于刷新或重启后恢复。
WebSocket `chat` 请求中的 `userResponse.answers` 携带问题 `id` 和 `answer`；服务端检查会话和问题
是否匹配，拒绝空回答、过期回答和重复提交。恢复时沿用暂停前的模型及文档上下文。
此功能要求 `langchain>=1.4.0`。

## LangSmith 监控

可选功能，在 `.env` 中配置：

```bash
LANGSMITH_API_KEY=your_key
LANGSMITH_PROJECT="WordAgent"
```

## 注意事项

- Word 服务启动和系统证书信任分别检查。Windows 的“安装证书”打开系统证书向导。macOS 启动服务时核对实际监听端口的证书并检查系统信任，点击“安装证书”后才请求将应用生成的证书加入当前用户的登录钥匙串。授权范围限定为 `localhost` 的 SSL 连接，安装后会再次验证。
- 证书位于 `wence_data/certs/localhost.crt`。macOS 旧版证书缺少服务器认证用途时会在启动前更新，应用证书过期或与私钥不匹配时也会重新生成。换证后需要再次确认信任。仅在本机使用私钥 `localhost-key.pem`，不要导入或分享该文件。验证加载项时使用 `https://localhost:3000/taskpane.html`。
- 桌面端启动时自动检查更新，也可在 Qt 的“设置 → 更新”中手动检查。首页和设置共用检查结果，按版本号从已发布的正式版和预发布版（含 beta）中选择最高版本。检查依次尝试 GitHub Releases 列表、`https://gh-proxy.com/` 镜像和项目官网的 `desktop-releases.json`。失败时可在状态文字上悬停查看原因，再点击“检查更新”重试。安装包优先从 GitHub 原链下载，失败时切换镜像，支持断点续传。安装前使用 GitHub 官方 API 或项目官网提供的文件大小和 SHA-256 校验下载内容。
- WPS 插件安装依赖 WPS Cloud 本地服务，通常监听 `58890` 端口；GUI 会尝试启动 `wpscloudsvr`。
- 如果 WPS 加载项显示旧代码、空白页或旧图标，先关闭 WPS 和调试进程，再清理 WPS CEF 缓存。
