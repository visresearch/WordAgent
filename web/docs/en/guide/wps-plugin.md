# Install WPS Word Add-in

## Prerequisites

- Completed backend installation as described in [Installation](./installation)
- Install WPS Office for desktop. Linux requires 12.1.2.24722 or later. Windows requires a version below 12.1.0.28043.
- On macOS, use a version that supports [WPS add-ins](https://bbs.wps.cn/topic/50515) and open WPS Office once to create its data folder.

## Installation Steps

### 1. Start the Backend Service

Double-click the `wence_ai` executable (or start it from source) and make sure the backend service is running.

### 2. Install the Add-in

In the WenCe AI desktop app, open **WPS Add-in** and click **wence_word_plugin → Install**. If WPS asks for confirmation, check the add-in name and address and select **Trust and Install**.

::: tip If the WPS installation dialog does not appear on macOS
[Some Mac versions of WPS](https://bbs.wps.cn/topic/47510) lack the installation service. WenCe AI will ask for confirmation in its own window. Check the address (by default, `http://127.0.0.1:3880/jsplugindir/`) and click **Trust and Install** to add it to the WPS `publish.xml` file.

When the status changes to **Configured**, keep WenCe AI running, save your documents, quit WPS with **⌘Q** and reopen it. If the data folder is missing, open WPS once and click **Refresh** in WenCe AI.
:::

![WPS add-in installation](/wps_install.png)

![Qt desktop interface](/pyQt.png)

### 3. Open WPS Writer

Launch WPS Writer. If a first-load confirmation dialog appears, click **Confirm**.

Once installed, you will see the WordAgent task pane sidebar and top ribbon buttons inside WPS Writer.

![WPS add-in sidebar](/wps_addon.png)

## Next Steps

Follow [Models & LLM Parameters](./api-config) to add and enable DeepSeek V4 Pro or another supported model before starting.
