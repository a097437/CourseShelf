# CourseShelf (課程收藏簿)

[繁體中文](README.md) | [English](README.en.md)

**CourseShelf** is a free, open-source native **Windows 10 / 11** desktop application for organizing and tracking the online courses you have purchased across any learning platform.

All data stays locally on your PC—**it is a real installable desktop app, not a web service, requires no browser to browse your collection, and needs no cloud account**. Manage course URLs, purchase prices, Baidu Netdisk & Google Drive links, passcodes, archive passwords, local folders, and watch progress all in one place.

---

## Features

- **100% Native Windows Desktop UI**: Built with Python 3.11+ and PySide6 (Qt 6 Widgets)—zero WebView or Electron overhead.
- **Smart Dual-Mode URL Auto-Fetch & Webpage Screenshot**:
  - Paste a course URL to automatically fetch the page title, artist/instructor name, and official cover image (`og:image`, JSON-LD, `__NEXT_DATA__`, and Coloso URL slug inference) in the background.
  - Falls back automatically to taking a real `1280×720` webpage screenshot via Windows' built-in headless Microsoft Edge (or Chrome) if no cover image is available, or on demand via the **Capture Webpage Screenshot** button.
- **Purchase Price & Multi-Currency Spending Summary**:
  - Track purchase price across `TWD`, `CNY`, `USD`, `JPY`, and `KRW`, sort by price high/low, and view live downloaded counts and per-currency totals in the status bar.
- **Baidu Netdisk & Google Drive Buyer Toolkit**:
  - Dedicated **Cloud URL**, **Passcode**, and **Archive Password** fields. Paste an entire seller delivery message (e.g., Baidu share text with passcode & archive password) to auto-parse and split cleanly (also works via `Ctrl+V` in the main window).
  - One-click **Open Cloud Link**, **Copy Passcode**, **Copy Archive Password**, and **Open Local Folder** in Windows Explorer.
  - Upgraded duplicate guard checks both normalized official course URLs and normalized Baidu Netdisk / Google Drive links.
- **Download Status, Watch Progress & Course Attributes**:
  - Filter and quickly mark download status (`Not Downloaded`, `Downloading`, `Downloaded`, `Archived`) and watch progress (`Unwatched`, `Watching`, `Completed`).
  - Tag subtitle availability (Traditional Chinese, Simplified Chinese, AI/Machine Chinese, Foreign, None) and bundled assets (brushes/project files).
- **Card Grid & List Views, Multi-Tag Filtering & Full `.zip` Backups**:
  - Smooth scrolling with 480px asynchronous thumbnail caching and debounced search.
  - Export/import `.zip` backups (`data.json` + `images/`) with Merge (deduplicates by course URL and cloud URL) and Replace All modes, fully backward-compatible with v1 backups.

### Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+N` | Add a new course |
| `Ctrl+V` | Quick-add from a copied course URL, Baidu/Google Drive share text, or clipboard image |
| `Ctrl+F` | Focus the search bar |
| `Ctrl+E` | Edit the selected course |
| `Delete` | Delete the selected course (with confirmation dialog) |

---

## Download & Installation (Windows 10 / 11)

1. Go to the **GitHub Releases** page and download `CourseShelf-Setup-x.y.z.exe`.
2. Run the installer to set up Start Menu and optional Desktop shortcuts.
3. When uninstalling, the uninstaller asks whether you want to keep or delete your personal course database and cover images.

#### Note on Windows SmartScreen Warning (Unsigned Installer)

Because CourseShelf is a free open-source project, the Windows installer is **not signed with a paid commercial code-signing certificate**. On first launch, Windows Defender SmartScreen may display a *"Windows protected your PC"* prompt.

If you downloaded the installer from the official GitHub Releases page:
1. Click **More info**.
2. Click **Run anyway** to proceed with installation.
3. Alternatively, you can inspect the source code and run CourseShelf directly from Python using the steps below.

---

## Try with Sample Data

A ready-to-use [`sample/sample-backup.zip`](sample/sample-backup.zip) containing **3 fictional sample courses** is included in the repository. After launching CourseShelf, click **Backup ▾ → Import Backup...** and select `sample/sample-backup.zip` to try out filtering, spending summary, and views immediately.

---

## Run from Source (Windows)

Requires **Python 3.11+**:

```powershell
git clone https://github.com/a097437/CourseShelf.git
cd CourseShelf

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python -m courseshelf
```

---

## Packaging & Building the Windows Installer

### PyInstaller Executable

```powershell
pip install pyinstaller
python scripts/generate_assets.py
python scripts/generate_sample_backup.py
pyinstaller CourseShelf.spec --noconfirm --clean
```

### Windows Installer (Inno Setup 6)

Compile [`installer/CourseShelf.iss`](installer/CourseShelf.iss) after running PyInstaller:

```powershell
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.1.0 installer\CourseShelf.iss
```

This produces `dist\CourseShelf-Setup-1.1.0.exe`. Pushing a `v*` git tag also triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to run tests, build the Windows `.exe` installer automatically, and publish it to GitHub Releases.

---

## Data Location & Backups

CourseShelf stores user data in `%APPDATA%\CourseShelf` (`C:\Users\<Username>\AppData\Roaming\CourseShelf`, also accessible via **Settings → Open Folder**):

- `courses.db` — SQLite database with schema versioning & automatic migrations
- `images/` — Resized cover images and `images/thumbs/` 480px cached thumbnails
- `settings.json` — Theme, view mode, and window geometry preferences
- `courseshelf.log` — Rotating application error log

---

## Contributing & Testing

```powershell
pip install pytest
pytest
```

All UI text strings are centralized in [`courseshelf/i18n.py`](courseshelf/i18n.py). Please see [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

---

## License

- Source code is licensed under the [MIT License](LICENSE).
- Third-party library licenses (PySide6 under LGPL-3.0, Pillow, platformdirs) are documented in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
