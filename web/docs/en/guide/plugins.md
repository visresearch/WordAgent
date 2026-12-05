# Plugin Management

Under **Settings → Plugins** in the WPS / Microsoft Word add-in, you can discover, install, and remove isolated Python plugins. Plugins run via the WordAgent backend to provide optional capabilities such as OCR, each inside its own dedicated Python environment.

![Plugin management page](/plugin.png)

## Plugin Status

Each plugin card displays its name, description, and package name or source. The button on the right reflects its current state:

| Button | Status & Action |
|---|---|
| **Download / Install** | Not installed yet; click to download the plugin and prepare its runtime |
| **Downloading… / Installing…** | Currently downloading, installing, or running compatibility checks |
| **Delete** | Installed; click to remove the plugin |
| **Deleting…** | Removal in progress |

Installation and removal run directly on the backend and refresh the list automatically—there is no need to click **Save settings** afterward. Keep the WordAgent backend running during these operations.

## Installing the OCR Plugin

The built-in catalog includes **`wordagent-plugin-ocr`**, which extracts text from images. When your chosen LLM cannot accept image inputs directly, WordAgent feeds the OCR text into conversation context automatically.

1. Find `wordagent-plugin-ocr` under **Settings → Plugins** and click **Download / Install**.
2. Monitor the **Installation log** at the bottom until it reports completion and the button changes to **Delete**.
3. Return to the chat tab, attach an image, and specify how you want the extracted text processed.

Example prompt in Agent mode:

```text
Extract the text from this image, organize it into clean paragraphs, and insert it into the current document.
```

The first installation downloads the Python runtime, OCR dependencies, and model weights, so timing depends on your network speed. Once installed, OCR is invoked automatically on demand.

## Installing a Custom Plugin

Enter a GitHub repository or plugin subfolder URL in the **Install a custom plugin** section at the bottom, then click **Install plugin** (or press `Enter`).

Supported URL formats (replace `owner`, `repo`, `main`, and folder path with real values):

```text
https://github.com/owner/repo
https://github.com/owner/repo/tree/main/plugin
```

If the plugin lives inside a subdirectory of a repository, provide that folder's URL. The target directory must contain an installable Python plugin project:

- `pyproject.toml` declaring the project name and `wordagent.plugins` entry points.
- `.py` source files compatible with the plugin's Python 3.11 runtime.
- An implementation conforming to the WordAgent plugin interface.

During installation, WordAgent validates the project structure, Python source, dependencies, and plugin interface, and runs the plugin's self-check. If any check fails, installation aborts, temporary files are cleaned up, and the reason is displayed.

Installed custom plugins appear in the plugin list. Already-installed plugins cannot be reinstalled in place—delete the existing version first.

## Removing a Plugin

Click **Delete** on an installed plugin card and wait for completion. Removal deletes the plugin files along with its isolated virtual environment.

- Catalog plugins revert to showing the **Download / Install** button after removal.
- Custom plugins are removed from the list; to reinstall, enter their GitHub URL again.

## Logs & Troubleshooting

Logs from the latest install or remove operation appear at the bottom of the page. On failure, an error banner appears at the top—inspect the log to pinpoint the cause before retrying.

### Plugin List Fails to Load

Confirm the WordAgent backend is running, then reopen **Settings → Plugins**.

### Custom Plugin URL Is Rejected

The input accepts `https://github.com/...` repository or folder URLs. Make sure the URL is complete and points directly to the plugin directory.

### Slow Download or Installation

Check the log to confirm Python, dependencies, or OCR models are still downloading, and check network connectivity to GitHub and package registries.

### Plugin Reported as Incompatible

Review the log details—common causes include a missing `pyproject.toml`, missing `wordagent.plugins` entry points, Python version mismatch, or a failed self-check. Fix the plugin project and reinstall.
