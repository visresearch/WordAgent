# Launch Microsoft Word Add-in

## Prerequisites

- Completed [WordAgent installation](./installation).
- Microsoft Word desktop edition or [Word for the web](https://word.cloud.microsoft/).
- The add-in requires **WordApi 1.6 or later** (Word LTSC 2024 or later on Windows desktop; Microsoft 365 / Word for the web must meet the same requirement).

The Microsoft Word add-in connects to the local WordAgent backend over HTTPS. Keep both WordAgent and its HTTPS service running while using the add-in.

## 1. Start the HTTPS Service & Trust the Certificate

Open the WordAgent desktop app and switch to the **Office Add-in** page:

1. Wait for HTTPS to start automatically. If it is stopped, click **Start HTTPS Service**.
2. On first use or after a certificate change, click **Install Certificate** and follow the instructions for your system below.
3. Click **Open in Browser** to verify that the local page loads without a certificate warning.

![Office add-in desktop setup](/MSoffice_pyQt.png)

On Windows, place the certificate into **Trusted Root Certification Authorities** in the certificate import wizard:

<div style="display:flex; gap:12px; flex-wrap:nowrap; align-items:flex-start;">
  <img src="/cert1.png" alt="Certificate installation step 1" style="flex:1 1 0; min-width:0; max-width:100%; height:auto;" />
  <img src="/cert2.png" alt="Certificate installation step 2" style="flex:1 1 0; min-width:0; max-width:100%; height:auto;" />
</div>

![Certificate installation step 3](/cert3.png)

On **macOS**, approve the system prompt to add the locally generated certificate to your login keychain. Trust is limited to SSL connections to `localhost` for your account. Wait for the app to confirm trust, then quit and reopen Word. A trusted certificate needs no further installation.

If the app replaces an older certificate, approve the new one. If verification fails, restart HTTPS and try again. If needed, use **Keychain Access** to check the displayed `localhost.crt` certificate and its SSL trust settings. Never import or share the private key `localhost-key.pem`.

## 2. Download `manifest.xml`

On the same page, click **Download manifest.xml** and save it locally. Then follow the section below for Word for the web, Windows desktop, or macOS desktop.

## 3. Word for the Web

1. Open [Word for the web](https://word.cloud.microsoft/) and sign in to Microsoft 365.
2. Navigate to **Home → Add-ins → More Add-ins → My Add-ins → Manage My Add-ins → Upload My Add-in**.
3. Upload the downloaded `manifest.xml`.
4. Refresh the Word page if the task pane does not appear immediately.

![Word for the web upload](/MSoffice_web.png)

## 4. Windows Desktop

1. Place `manifest.xml` in a dedicated empty folder.
2. Right-click the folder, open **Properties → Sharing → Share**, add `Everyone`, and note the network path.

![Shared folder configuration](/share_folder.png)

3. In Word, go to **File → Options → Trust Center → Trust Center Settings → Trusted Add-in Catalogs**.
4. Add the network path from the previous step, check **Show in Menu**, and restart Word.

![Trusted Add-in Catalogs](/trusted_center.png)

5. If the **Developer** tab is not shown on the ribbon, enable it under **File → Options → Customize Ribbon**.

![Customize Ribbon](/custom_ribbon.png)

6. Open **Developer → Add-ins → Shared Folder → WenCe AI Assistant**.

![Load add-in from shared folder](/load_addin.png)

## 5. macOS Desktop

1. Quit Microsoft Word completely.
2. Create the Word sideloading folder in Terminal:

```bash
mkdir -p ~/Library/Containers/com.microsoft.Word/Data/Documents/wef
```

3. Copy the downloaded `manifest.xml` into that folder (for example, from `Downloads`):

```bash
cp ~/Downloads/manifest.xml ~/Library/Containers/com.microsoft.Word/Data/Documents/wef/manifest.xml
```

4. Reopen Word and launch **WenCe AI Assistant** from **Insert / Home → Add-ins → My Add-ins**.

If the add-in does not appear, double-check the manifest filename and path, and confirm that Word was completely closed when copying the file.

## 6. Start Using

Once the add-in appears, continue to [Models & LLM Parameters](./api-config) to configure DeepSeek V4 Pro or another supported model.
