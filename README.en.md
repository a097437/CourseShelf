# CourseShelf (課程收藏簿)

[繁體中文](README.md) | [English](README.en.md)

**CourseShelf** is a free, open-source native desktop application for organizing and tracking the online courses you have purchased across any learning platform.

All data stays locally on your computer—**it is a real installable desktop app, not a web service, requires no browser to browse your collection, and needs no cloud account**.

---

## Screenshots

> Placeholder paths for release screenshots (place PNG captures in [`docs/screenshots/`](docs/screenshots/)):

| Main Window (Card Grid · Light Theme) | Main Window (Dark Theme & Tag Filter) |
| :---: | :---: |
| `![Card Grid Light](docs/screenshots/main-grid-light.png)` | `![Card Grid Dark](docs/screenshots/main-grid-dark.png)` |

| Course Detail Panel | Add / Edit Course Dialog |
| :---: | :---: |
| `![Course Detail](docs/screenshots/course-detail.png)` | `![Course Editor](docs/screenshots/course-editor.png)` |

---

## Features

- **100% Native Desktop UI**: Built with Python 3.11+ and PySide6 (Qt 6 Widgets)—zero WebView or Electron overhead.
- **Platform-Agnostic Organizer**: Works with any online learning website. Displays the site domain automatically, and additionally supports automatic region labeling and instructor name guessing for supported `/products/<role>-<instructor>-<locale>` URL patterns.
- **Card Grid & List Views**:
  - Cards display a 16:9 thumbnail, instructor, site badge, title, tags, and a 2-line notes preview.
  - Double-click any course to open the Detail Panel with a large cover view, full notes, added/updated dates, and a safe **Open Course Page** button (launches your OS default browser and strictly accepts `https://` URLs only).
- **Multi-Tag Filtering, Debounced Search & Sorting**:
  - Click tags in the left sidebar (with per-tag course counts) to filter; supports multi-select.
  - Debounced search box plus background asynchronous 480px thumbnail caching keeps scrolling smooth even with 500+ courses.
  - Sort by Recently Added, Instructor A→Z, or Course Title.
- **Flexible Cover Image Handling**:
  - Choose a file, drag & drop an image onto the dialog, or paste directly from the clipboard (JPG, PNG, WebP, GIF).
  - Automatically downscales images wider than 1600px before saving, generates 480px cached thumbnails, and deletes old image files when replacing covers or deleting courses.
  - Courses without an image display a deterministic color block hashed from the instructor's name with their first two characters.
- **Quick Paste (`Ctrl+V`) & Duplicate URL Detection**:
  - Press `Ctrl+V` in the main window to immediately open the Add Course dialog pre-filled with a copied URL or clipboard image.
  - Warns inline if a course URL already exists in your list (ignoring query parameters and trailing slashes).
- **One-Click Plain-Text List Copy**: Copies the currently filtered list to the clipboard (`Instructor｜Title　#Tags` followed by the URL on the next line).
- **Full `.zip` Backup Export & Import**:
  - Exports `data.json` and `images/` into a single `.zip` archive.
  - Imports in **Merge** mode (skips duplicate URLs) or **Replace All** mode (with an extra confirmation prompt).
- **Polish & Reliability**: High-DPI ready, Light / Dark / System theme support, saved window size & position, friendly error dialogs, and rotating local log files.

### Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+N` | Add a new course |
| `Ctrl+V` | Quick-add from a URL or image in the clipboard |
| `Ctrl+F` | Focus the search bar |
| `Ctrl+E` | Edit the selected course |
| `Delete` | Delete the selected course (with confirmation dialog) |

---

## Download & Installation

### Windows 10 / 11

1. Go to the **GitHub Releases** page and download `CourseShelf-Setup-x.y.z.exe`.
2. Run the installer to set up Start Menu and optional Desktop shortcuts.
3. When uninstalling, the uninstaller asks whether you want to keep or delete your personal course database and cover images.

#### Note on Windows SmartScreen Warning (Unsigned Installer)

Because CourseShelf is a free open-source project, the Windows installer is **not signed with a paid commercial code-signing certificate**. On first launch, Windows Defender SmartScreen may display a *"Windows protected your PC"* prompt.

If you downloaded the installer from the official GitHub Releases page:
1. Click **More info**.
2. Click **Run anyway** to proceed with installation.
3. Alternatively, you can inspect the source code and run CourseShelf directly from Python using the steps below.

### macOS

1. Download `CourseShelf-x.y.z-macOS.dmg` from **GitHub Releases**.
2. Open the `.dmg` and drag `CourseShelf.app` into `Applications`.
3. Because the bundle is unsigned, right-click `CourseShelf.app` and choose **Open** (or allow it under *System Settings → Privacy & Security*) on first launch.

---

## Try with Sample Data

A ready-to-use [`sample/sample-backup.zip`](sample/sample-backup.zip) containing **3 fictional sample courses** is included in the repository. After launching CourseShelf, click **Backup ▾ → Import Backup...** and select `sample/sample-backup.zip` to try out filtering, search, and views immediately.

---

## Run from Source

Requires **Python 3.11+** on Windows, macOS, or Linux:

```bash
git clone https://github.com/a097437/CourseShelf.git
cd CourseShelf

python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -r requirements.txt
python -m courseshelf
```

---

## Packaging & Building Installers

### PyInstaller Executable / App Bundle

```bash
pip install pyinstaller
python scripts/generate_assets.py
python scripts/generate_sample_backup.py
pyinstaller CourseShelf.spec --noconfirm --clean
```

### Windows Installer (Inno Setup 6)

Compile [`installer/CourseShelf.iss`](installer/CourseShelf.iss) after running PyInstaller:

```powershell
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=0.1.0 installer\CourseShelf.iss
```

This produces `dist\CourseShelf-Setup-0.1.0.exe`. Pushing a `v*` git tag also triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to build Windows `.exe` and macOS `.dmg` installers automatically and upload them to GitHub Releases.

---

## Data Location & Backups

CourseShelf uses `platformdirs` to store user data in standard OS locations (also accessible via **Settings → Open Folder**):

- **Windows**: `%APPDATA%\CourseShelf` (`C:\Users\<Username>\AppData\Roaming\CourseShelf`)
- **macOS**: `~/Library/Application Support/CourseShelf`
- **Linux**: `~/.local/share/CourseShelf`

Inside this folder:
- `courses.db` — SQLite database with schema versioning & automatic migrations
- `images/` — Resized cover images and `images/thumbs/` 480px cached thumbnails
- `settings.json` — Theme, view mode, and window geometry preferences
- `courseshelf.log` — Rotating application error log

---

## Contributing & Testing

Run the test suite with `pytest`:

```bash
pip install pytest
pytest
```

All UI text strings are centralized in [`courseshelf/i18n.py`](courseshelf/i18n.py) to make localization straightforward. Please see [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

---

## License

- Source code is licensed under the [MIT License](LICENSE).
- Third-party library licenses (PySide6 under LGPL-3.0, Pillow, platformdirs) are documented in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
