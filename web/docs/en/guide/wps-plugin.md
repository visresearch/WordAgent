# Install WPS Word Add-in

## Prerequisites

- Completed backend installation as described in [Installation](./installation)
- WPS Office desktop edition installed (Windows or Linux)
- Supported WPS versions: Linux 12.1.2.24722 or later; Windows below 12.1.0.28043

::: info macOS Users
Automatic WPS add-in installation currently targets Windows and Linux. macOS users should use the [Microsoft Word Add-in](./msword-plugin).
:::

## Installation Steps

### 1. Start the Backend Service

Double-click the `wence_ai` executable (or start it from source) and make sure the backend service is running.

### 2. Install the Add-in

In the backend Qt desktop window, click **wence_word_plugin → Install** to register the add-in in WPS automatically. On first installation, a trust prompt will appear—select **Trust and Install**.

![WPS add-in installation](/wps_install.png)

![Qt desktop interface](/pyQt.png)

### 3. Open WPS Writer

Launch WPS Writer. If a first-load confirmation dialog appears, click **Confirm**.

Once installed, you will see the WordAgent task pane sidebar and top ribbon buttons inside WPS Writer.

![WPS add-in sidebar](/wps_addon.png)

## Next Steps

Follow [Models & LLM Parameters](./api-config) to add and enable DeepSeek V4 Pro or another supported model before starting.
