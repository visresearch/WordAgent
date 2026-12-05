# Installation

WordAgent supports Windows, Linux, and macOS. Standard users are advised to download the platform installer or portable archive; developers can run directly from source.

## Option 1: Platform Installer (Recommended)

### 1. Download a Release

Go to [GitHub Releases](https://github.com/visresearch/WordAgent/releases) and download the package matching your OS and architecture:

| OS | Recommended File | Notes |
|---|---|---|
| Windows 10/11 x86_64 | `wence_ai-windows-x86_64-installer.exe` | Windows setup wizard |
| Ubuntu 22.04 / Debian x86_64 | `wence_ai-linux-x86_64.deb` | Debian package |
| macOS 10.15+ Apple Silicon | `wence_ai-macos-arm64.dmg` | macOS disk image |

Current macOS releases are ARM64 only (Apple Silicon M-series chips). Intel Mac users should run from source or wait for an x86_64 build.

### 2. Install the Application

**Windows**

Double-click `wence_ai-windows-x86_64-installer.exe` and follow the installation wizard.

**Linux**

Run in your download directory:

```bash
sudo dpkg -i ./wence_ai-linux-x86_64.deb
```

If missing dependencies are reported, run:

```bash
sudo apt-get install -f
```

**macOS**

1. Double-click `wence_ai-macos-arm64.dmg`.
2. Drag **WenCe AI.app** into the **Applications** folder.
3. Launch WenCe AI from Applications.

Because the app is not distributed via the Mac App Store, macOS may block the first launch. Right-click the app in Finder and choose **Open**; if it is still blocked, go to **System Settings → Privacy & Security** and allow opening the app from GitHub Releases.

### 3. Launch and Install the Add-in

Start the **WenCe AI / WordAgent** desktop app. It launches the local backend and provides setup screens for both WPS Word and Microsoft Word add-ins.

- WPS users: see [Install WPS Word Add-in](./wps-plugin).
- Microsoft Word users: see [Launch Microsoft Word Add-in](./msword-plugin).

Once the add-in is visible, follow [Models & LLM Parameters](./api-config) to add DeepSeek V4 Pro or another supported model.

## Option 2: Portable Archive

Download the full archive from [GitHub Releases](https://github.com/visresearch/WordAgent/releases):

| OS | File |
|---|---|
| Windows 10/11 x86_64 | `wence_ai-windows-x86_64-full.zip` |
| Ubuntu 22.04 x86_64 | `wence_ai-linux-x86_64-full.zip` |
| macOS 10.15+ Apple Silicon | `wence_ai-macos-arm64-app.zip` |

On Windows and Linux, extract the archive and run `wence_ai`. On macOS, extract **WenCe AI.app**, move it to **Applications**, and launch it (following the macOS security note above if prompted).

::: warning Do not run directly inside the ZIP archive
Extract the entire archive to a permanent folder first; otherwise bundled add-ins, Skills, and other assets may fail to load.
:::

## Option 3: Run from Source

### Environment Requirements

| Dependency | Version / Platform |
|---|---|
| Node.js | 22.12.0 |
| pnpm | 9 or compatible |
| wpsjs | 2.2.3 (only required for building the WPS add-in) |
| Python | 3.11.14 |
| OS | Windows 10/11, Ubuntu 22.04, or macOS 10.15+ |

### 1. Build the Frontend Add-in

WPS Word add-in:

```bash
cd frontend/wps_word_plugin
pnpm install
pnpm build
```

Microsoft Word add-in:

```bash
cd frontend/microsoft_word_plugin
pnpm install
pnpm build
```

### 2. Run the Backend

```bash
cd backend
uv venv --python 3.11.14
uv sync
uv run python main.py
```

`uv run` automatically uses the project's virtual environment, so manual `.venv` activation is usually unnecessary.

### 3. Build Distribution Packages (Optional)

First build the shared PyInstaller application bundle:

```bash
cd backend
uv run pyinstaller ../packaging/pyinstaller/package.spec --clean --noconfirm
```

Then run the packaging script for your OS:

```bash
# Linux .deb
bash packaging/linux/build-deb.sh

# macOS .app.zip and .dmg
bash packaging/darwin/build-packages.sh
```

On Windows, run in PowerShell:

```powershell
.\packaging\windows\build-installer.ps1
```

## Next Steps

After installing, continue with [Quick Start](./quick-start) or jump directly to [Models & LLM Parameters](./api-config).
