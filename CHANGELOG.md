# Changelog

## [v0.7.1]

### Changed
- 整理重构后端代码
- Word和WPS文档只通过编辑器接口解析。模板仿写和文字预览直接使用已保存的全文JSON。
- WPS读取公式时保留编辑器返回的公式文本，写入可编辑公式时仍可使用LaTeX。

### Fixed
- 修复macOS安装TLS证书问题
- 修复Word插入页码失败时可能清空原页脚的问题。支持动态域的Word版本会在新副本中完成修改，请另存副本。
- 修复Word按段落ID读取表格单元格时内容为空的问题。
- 修复按粗体、字号、颜色等样式搜索时结果不准确的问题。组合筛选时，同一处文字须同时满足所有样式条件。
- 修复Word按样式搜索时，套用字符样式的文字和单元格内混合格式的文字可能被漏掉的问题。
- 修复Word图片加载失败后仍提示生成成功并留下空段落的问题。
- 修复Word插入图片时丢失替代文字的问题。
- 修复Word仿写时无法复用模板图片的问题。
- 修复WPS提取模板图片时改变选区、覆盖剪贴板和多张图片重名的问题。
- 修复WPS插入图片失败后仍提示生成成功并留下空段落的问题。
- 修复单个模板数据损坏导致画廊无法加载，以及PDF预览异常导致模板保存失败的问题。
- 修复含空白或合并单元格的DOC模板无法显示文字预览的问题。
- 修复模板提示词接近5万字符时可能无法保存，以及窄窗口下看不到保存冲突提示的问题。

## [v0.7.0]

### Added
- Windows、Linux和macOS支持单实例运行，再次启动文策AI时自动唤起已有窗口。
- Agent模式支持用Python绘制曲线图等图表，并以PNG图片插入Word或WPS文档。

### Changed
- 桌面终端随窗口宽度自动换行，长网址和日志无需横向滚动。
- Agent的Python计算和绘图在独立进程中运行，限制可用接口、执行时间和内存占用。
- 更新py依赖
- 可在「通用 → 基础设置」中将 AI 面板初始缩放设为 100%、125%（默认）或 150%。手动缩放范围为 75% 至 200%，每次调整 25 个百分点。

## [v0.7.0-beta.3]

### Added
- 添加Ctrl+正负符号缩放前端面板的功能
- 添加粘贴板粘贴图片到对话窗口的功能

### Fixed
- 修复部分 macOS 版 WPS 无法弹出加载项安装窗口的问题。WPS 安装服务不可用时，可在文策 AI 中确认安装，完全退出并重启 WPS 后生效。
- 修复思考无法停止运行的bug
- 修复read_document工具调用失败前端输出的bug

### Changed
- 更新py依赖

## [v0.7.0-beta.2]

(注意：此版本为beta测试版本)

### Added
- 添加模版画廊，完成仿写功能
- 添加模版summary和模版writing skill
- QtGUI添加设置界面
- 添加LLM单次调用断流重试功能
- 添加自动更新功能
- 添加前端加载项和后端GUI的深浅色设置

### Fixed
- 删除QtwebEngine，使用Qt原生代替，减小安装包体积
- 润色token计量柱状图
- 移除文档meta信息全局提示词，添加list_document工具，返回文档meta信息

### Changed
- 更新官网文档，添加英日语
- 优化后端终端日志输出

## [v0.7.0-beta.1]

(注意：此版本为beta测试版本)

### Added
- 支持理解和生成word公式
- 添加视觉辅助工具view_document和复制文档工具copy_document
- 添加提取和使用文档模版功能
- 添加adjust_document工具和read_document页边距meta元素

### Fixed
- 修复[wps的ribbon.js重复创建窗口](https://github.com/visresearch/WordAgent/issues/8)的bug
- 修复mcp-server有多个加载项侧栏连接报错的bug

### Changed
- 更新py依赖
- 将PDF功能移到插件

## [v0.6.4]

### Added
- 允许不同WPS窗口多个session同时运行，但是不允许单个WPS窗口跨session并发运行
- WPS前端加载项手动实现ctrl鼠标滚轮zoom缩放界面

### Fixed
- 优化提示词
- 修改table的jsonschema格式
- 修改delete_document工具输入参数为startParaID和endParaID，前端允许删除表格

### Changed
- 更新py依赖
- 更新web文档

### Deleted
- 移除fields旧字段
- 移除前端回退光标位置的兜底策略

## [v0.6.3]

### Added
- 修订username改为文策AI

### Fixed
- 添加tool_history中间件，记录工具调用历史，修复停止工具调用后接入新问题消息不合法的bug
- 修复前端加载项警告图标bug
- 修复Microsoft Word加载项发送停止信号后仍然不停止的问题
- 修复Microsoft Word加载项在聊天时chat面板会强制滚动到最底部的问题（无效）
- 修复Microsoft Word加载项图片读取的bug
- 修复linux系统下wps前端加载项修订bug

### Changed
- 更新py依赖
- 删除冗余i18n文件
- 优化系统提示词

## [v0.6.3-beta.2]

(注意：此版本为beta测试版本)

### Fixed
- 修复ubuntu系统启动软件Qt报错
- 修复模型编辑设置下拉列表的bug

## [v0.6.3-beta.1]

(注意：此版本为beta测试版本)

### Changed
- 更新py依赖
- 微调前端界面
- Microsoft Word 加载项同步模型参数弹窗
- 修改官网文档和README

### Fixed
- 修复mcp_connetion测试连接405的问题
- 整理拆分中间件py代码
- 修复取消修订造成原段落破坏问题
- 优化确认修订延迟问题
- 修正 Microsoft Word 功能区按钮名称为“AI辅助写作助手”，同步安装清单并更换为蓝色机器人图标
- 修复 Word 图标被替换成默认图标：静态服务的图片响应不再发送禁止缓存头，页面和脚本仍禁用缓存
- 修复 Microsoft Word 插件管理页删除无效：点击直接删除，防止重复请求，删除完成后刷新列表，失败显示原因并支持重试
- 修复 Microsoft Word 设置页原生确认框导致的提示词清空、提供商删除、Skill 删除和缓存清理无效，模型列表获取失败改为页内提示
- 修复 Word 设置页语言重新加载、长期记忆开关被全局保存覆盖、模型列表添加后消失，以及数据删除接口失败时误报成功的问题
- Word 模型参数确认改为直接调用 Vue 事件，兼容受限宿主；MCP 无效配置在保存前提示错误，插件安装防止重复点击
- Microsoft Word 接受／拒绝修订改为统一读取和提交，安全时使用原生集合接口；包含本轮格式修订、保护原有修订，失败时保留批次以便重试，并记录队列等待及 Office 同步耗时

### Added
- 添加MCP工具供外部agent调用，目前有待完善，作为测试功能
- 添加plugin集成功能，将ocr模块作为外部插件安装导入
- 添加LLM设置界面，可以设置模型推理程度、温度、top_p、输出最大token数等参数

## Deleted
- 删除允许思考按钮
- 删除个性化界面的温度调节功能

## [v0.6.2]

### Added
- ask_user 支持单次批量提出 1–4 道必要问题，每题保留 2–4 个选项或自由填写，兼容旧单题记录与断点恢复
- 添加连接测试模型接口和前端按钮
- 添加人在回路功能，添加ask_user工具，添加agent反问用户行为
- 添加多国语言

### Changed
- 将文档强制全文复查改为按需局部检查，默认每个范围最多一轮检查、一轮修正，避免反复润色与读写消耗 token；保留失败、超时后的必要状态恢复
- Microsoft Word 模型连接测试结果移至对应提供商卡片下方，避免提供商删除或重排后结果错位
- 更新py依赖
- 修改README和web文档
- 修改token统计曲线面板

### Fixed
- 更新检查支持 GitHub Release API 失败后自动回退至 gh-proxy.com，覆盖超时、HTTP 错误及无效响应
- 对齐 backend/.env.example 与代码默认值
- 修复 edit_document 字符样式引用未生效：按当前会话、文档的最近样式表解析 rStyle，WPS / Microsoft Word 写入前校验；保持段落 pStyle 和段落标记不变
- 修复 WPS 删除失败时未经验证即报告已撤销的问题：核对原段落 ID、内容和全文，恢复未确认时明确要求重新读取，并清理文档缓存
- 限制同轮同段落的重复字符格式修正，阻止无进展后的删除重建；文档写操作异常不再自动重放，失败后须重新读取有效目标
- 修复指定文档不存在时误回退到活动文档执行修改的问题
- 优化系统提示词
- 修复pytest测试代码

## [v0.6.1]

### Added
- 后端添加dashboard面板，统计token使用情况

### Changed
- 更新py依赖
- 修改README和web文档

### Fixed
- 修复Microsoft word加载项manifest无效问题
- 修复dashboard查询数据库移到QThreadPool
- 修复异步长期记忆提取问题
- 修复每次请求创建独立ThreadPoolExecutor，停止对话后可能出现孤儿线程的bug

## [v0.6.0]

### Added
- 适配Microsoft word加载项，WordAPI需要1.6版本及以上
- 添加CONTRIBUTING.md和SECURITY.md
- 添加调整过后的内置skill
- 前端添加中英文切换
- read_document工具full模式返回值添加page信息
- 添加insert_break工具，插入分页符
- 添加create_document工具，创建新文档
- 添加generate_document和insert_break工具的前端返回值，方便agent直接理解
- 添加edit_document工具，修改段落内容，保持pStyle和paraID不变

### Changed
- 更改temputure默认值和取值范围
- 更新所有py依赖
- 更新所有node依赖部分
- 更新官网web文档
- 将WPS红蓝批注改为原生的修订模式
- 将Microsoft Word红蓝高亮修改为原生的修订模式
- 修改generate_document工具schema中table字段，把table放到了paragraphs的中间，用来表示表格是段落的一部分，表示表格在段落中的位置(read_document工具的json schema也已同步修改)
- 规定空段落也必须要有pStyle
- 注释掉运行subagent的相关代码，修改提示词增加主智能体的review功能
- 使用langchain官方create_agent方法和middleware的写法重构后端单智能体
- 重构上下文压缩功能
- 设置docID为search_document和read_document工具的必填参数

### Fixed
- 修复search_document工具搜不到表格内部段落的bug
- 修复上下文溢出重试的bug
- 修复历史遗留工具名拼错的bug
- 修复未定义的Microsoft word旧内容控件
- 优化上下文压缩的系统提示词
- 取消加载SKILL上下文最大限制截断
- 修复空白段落的bug
- 修复read_document工具没有读取到文档图片样式信息的问题
- 修复insertParaID参数为0时的规则，不再只允许空文章
- 修复换行换页导致的锚点定位错误的bug
- 同步修复删除工具的提示词，取消pending删除段落机制，删除段落在修订模式下立即生效
- 编写InvalidToolCallMiddleware中间件拦截invalid_tool_calls提示重新调用模型

## [v0.6.0-beta.2]

(注意：此版本为beta测试版本)

### Added
- 适配Microsoft word加载项，WordAPI需要1.6版本及以上

### Fixed
- 修复search_document工具搜不到表格内部段落的bug

## [v0.6.0-beta.1]

(注意：此版本为beta测试版本，只支持WPS Word加载项，Microsoft Word加载项将后续版本中支持)

### Added
- 添加CONTRIBUTING.md和SECURITY.md
- 添加调整过后的内置skill
- 前端添加中英文切换
- read_document工具full模式返回值添加page信息
- 添加insert_break工具，插入分页符
- 添加create_document工具，创建新文档
- 添加generate_document和insert_break工具的前端返回值，方便agent直接理解
- 添加edit_document工具，修改段落内容，保持pStyle和paraID不变

### Changed
- 更改temputure默认值和取值范围
- 更新所有py依赖
- 更新所有node依赖部分
- 更新官网web文档
- 将WPS红蓝批注改为原生的修订模式
- 将Microsoft Word红蓝高亮修改为原生的修订模式
- 修改generate_document工具schema中table字段，把table放到了paragraphs的中间，用来表示表格是段落的一部分，表示表格在段落中的位置(read_document工具的json schema也已同步修改)
- 规定空段落也必须要有pStyle
- 注释掉运行subagent的相关代码，修改提示词增加主智能体的review功能

### Fixed
- 修复上下文溢出重试的bug
- 修复历史遗留工具名拼错的bug
- 修复未定义的Microsoft word旧内容控件
- 优化上下文压缩的系统提示词
- 取消加载SKILL上下文最大限制截断
- 修复空白段落的bug
- 修复read_document工具没有读取到文档图片样式信息的问题
- 修复insertParaID参数为0时的规则，不再只允许空文章
- 修复换行换页导致的锚点定位错误的bug
- 同步修复删除工具的提示词，取消pending删除段落机制，删除段落在修订模式下立即生效

## [v0.5.2]

### Added
- 添加系统托盘功能
- 添加macOS打包

### Fixed
- 修复deb包安装后，软件没有权限修改/opt目录下文件bug，配置文件目录修改到~/.wence_ai下

### Changed
- 修改OCR识别图片为灰度图片
- 更新所有py依赖
- 修改图标
- 修改README

## [v0.5.1]

### Fixed
- 修复多智能体模式生成文档的json schema不同步的问题
- 修复Microsoft word加载项paraID的问题，放弃使用paraIndex，使用隐藏书签实现paraID
- 修复了旧的提示词会干扰agent调用generate_document工具生成文档的问题
- 修复了Microsoft word加载项重复隐藏书签的bug
- 修复了generate_document工具的提示词
- 修复前端about界面版本号不匹配的问题

### Added
- 添加系统logger，记录系统运行日志，添加终端level颜色警告
- 添加Microsoft word加载项上下文圆环

### Deleted
- 删除Microsoft word加载项paraIndex索引漂移补偿的逻辑，简化代码

### Changed
- 更新py依赖
- 修改Microsoft word加载项批注高亮
- 加大短期记忆上下文参数
- 修改generate_document工具，insertParaID参数为必填参数，约定0代表空文章开头

## [v0.5.0]

### Added
- 添加新版打包脚本，生成installer.exe和deb包
- 添加issue模板和pull request模板

### Fixed
- 修复microsoft word加载项的paraID的问题，用paraIndex充当paraID，使用索引漂移补偿的方式
- 修复microsoft word选区preview等小问题

### Changed
- 修改文档和官网内容

## [v0.4.6]

### Fixed
- json schema样式已经变更，同步表格cell的情况
- 修复wps空文章，导致插入第一个段落出现段落对象无法显示的问题

### Added
- 添加前端获取当前版本号的接口，在about中显示版本号

### Changed
- 修改README和文档内容

## [v0.4.5]

### Added
- read_document工具添加mode参数，适配轻量读取模式

### Fixed
- 优化前端wps插件search_document工具调用，添加原生的轻量搜索
- 修复后端传输的原始LLM信息
- 优化搜索工具解析全文导致WPS UI暂时卡死的问题
- 修复短期记忆的bug

### Changed
- 修改README和文档内容


## [v0.4.2]

### Fixed
- 修复非多模态大模型，输入图片接口报错，应该降级为OCR读取图片
- 修复chatinput输入框输入文字过长，显示问题
- 修复前端紧凑列表会显示成一排的bug

### Changed
- 修改文档和官网内容

## [v0.4.2]

### Fixed
- Microsoft word加载项利用隐藏书签的name，随机一个9位uid，作为paraID
- 删除段落暂时使用用户手动删除方案

### Changed
- 修改Microsoft word加载项深度思考内容展开条件
- 修改文档和官网内容

### Added
- 添加运行python工具

## [v0.4.1]

### Added
- 添加paraIndex和paraID到json schema
- 添加版本检查功能

### Fixed
- 修复深度思考，重复进入深度思考前端不能更新的问题

### Changed
- 修改深度思考内容展开条件
- 修改文档

## [v0.4.0]

### Added
- WPS Word支持多文档编辑
- 添加file工具

### Changed
- 解耦memory和context
- 单多智能体模式复用tools代码
- 重构长期记忆memory.md
- 增强短期记忆
- 修改wence_data结构
- 优化提示词结构

### Fixed
- 修复后端有时候会done两次，记录两次相同的AI回答的问题
- 修复上一个提交，引入的删除文档工具调用前端处理的bug以及批注缺失的bug
- 将generate_document和delete_document加入pending，在pending中计算好index，放到done之后执行修改文档

## [v0.3.6]

### Added
- 多智能体模式与单智能体模式评估

### Fixed
- 前端search_document工具调用bug
- 防御MCP工具调用报错问题
- Mutli-agent运行问题

### Changed
- 提取长期记忆改为异步，不阻塞done
- 重构多智能体模式plan
- 修改官网文档

## [v0.3.5]

### Added
- Microsoft Word 自签证流程

### Changed
- 官网/文档内容更新

### Fixed
- Microsoft Word 插件深度思考bug
- 前端插件历史会话bug

---

## [v0.3.4] - 2026-04-20

### Changed
- 官网/文档内容更新

### Fixed
- SKIlls 工具问题
- 深度思考bug

---
