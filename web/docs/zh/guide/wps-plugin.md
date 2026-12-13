# 安装 WPS 加载项

## 前提条件

- 已完成 [安装方式](./installation) 中的后端服务部署
- 已安装 WPS Office 桌面版。Linux 需 12.1.2.24722 及以上，Windows 需 12.1.0.28043 以下。
- macOS 请使用支持 [WPS 加载项](https://bbs.wps.cn/topic/50515) 的版本，先打开一次 WPS Office，让它创建用户数据目录。

## 安装步骤

### 1. 启动后端服务

双击运行 `wence_ai` 可执行文件（或通过源码启动），确保后端服务已正常运行。

### 2. 安装加载项

在文策 AI 桌面程序中打开 **WPS 加载项**，点击 **wence_word_plugin → 安装**。如果 WPS 弹出信任提示，核对加载项名称和地址后选择 **信任并安装**。

::: tip macOS 没有弹出 WPS 的安装窗口
[部分 Mac 版 WPS](https://bbs.wps.cn/topic/47510) 不提供安装服务。这时文策 AI 会显示确认窗口。核对地址（默认为 `http://127.0.0.1:3880/jsplugindir/`）后，点击 **信任并安装**。文策 AI 会将加载项地址写入 WPS 的 `publish.xml`。

看到 **已配置** 后，保持文策 AI 运行，保存文档，在 WPS 中按 **⌘Q** 完全退出，再重新打开 WPS。如果提示找不到数据目录，请先打开一次 WPS，再回到文策 AI 点击 **刷新**。
:::

![](/wps_install.png)

![QT界面](/pyQt.png)


### 3. 打开 WPS Word

打开 WPS Word，首次加载时可能会弹出加载提示，选择 **确认** 即可。

安装成功后，你可以在 WPS Word 中看到文策 AI 的侧边面板和上边工具栏按钮。

![WPS加载项](/wps_addon.png)

## 下一步

请参考 [配置大模型服务](./api-config)，添加并启用 DeepSeek V4 Pro 后开始使用。
