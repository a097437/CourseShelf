# CourseShelf (課程收藏簿)

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | [English](README.en.md)

**CourseShelf** is a free, open-source native **Windows 10 / 11** desktop application for organizing and tracking the online courses you have purchased across any learning platform.

All data stays locally on your PC—**it is a real installable desktop app, not a web service, requires no browser to browse your collection, and needs no cloud account**. Manage course URLs, purchase prices, Baidu Netdisk & Google Drive links, passcodes, archive passwords, local folders, and watch progress all in one place.

![CourseShelf main window: navigation on the left, course covers in the middle, details on the right](docs/screenshots/cover-shelf-en.png)

---

## Features

- **100% Native Windows Desktop UI**: Built with Python 3.11–3.13, PySide6 (Qt 6 Widgets) and FluentQt components for a Windows 11 look. The interface is not a wrapped web page.
- **Smart Dual-Mode URL Auto-Fetch & Webpage Screenshot**:
  - Paste a course URL to automatically fetch the page title, artist/instructor name, and official cover image (`og:image`, JSON-LD, `__NEXT_DATA__`, and Coloso URL slug inference) in the background.
  - Coloso and Fast Campus course pages are read in the most detail: price, categories, subtitles, bundled assets, introduction, and syllabus are filled in as well.
  - Falls back automatically to taking a real `1280×720` webpage screenshot via Windows' built-in headless Microsoft Edge (or Chrome) if no cover image is available, or on demand via the **Capture Webpage Screenshot** button.
- **Find courses**: search Google, Coloso, Fast Campus, CLASS101, Udemy and Hahow inside the app, then press Save course to fill in the details. Courses you already have are marked. Common keywords are changed to Korean or Japanese where a site needs it, and pages can be translated. Pages are shown by the browser built into Windows, so the installer stays the same size.
- **Purchase Price & Multi-Currency Spending Summary**:
  - Track purchase price across `TWD`, `CNY`, `USD`, `JPY`, and `KRW` and view live downloaded counts and per-currency totals in the status bar.
- **Baidu Netdisk & Google Drive Buyer Toolkit**:
  - Dedicated **Cloud URL**, **Passcode**, and **Archive Password** fields. Paste an entire seller delivery message (e.g., Baidu share text with passcode & archive password) to auto-parse and split cleanly (also works via `Ctrl+V` in the main window).
  - One-click **Open Cloud Link**, **Copy Passcode**, **Copy Archive Password**, and **Open Local Folder** in Windows Explorer.
  - Upgraded duplicate guard checks both normalized official course URLs and normalized Baidu Netdisk / Google Drive links.
- **Download Status, Watch Progress & Course Attributes**:
  - Download status is a processing pipeline: `Not downloaded` → `Downloading` → `To unpack` → `To upload` → `In my cloud` / `On archive drive` / `Cloud + drive backup`. Watch progress (`Not started`, `Watching`, `Finished`) and file integrity are tracked too.
  - Tag subtitle availability (Traditional Chinese, Simplified Chinese, AI/Machine Chinese, Foreign, None) and bundled assets (brushes/project files).
- **Card, List & Board Views, Multi-Tag Filtering & Full `.zip` Backups**:
  - The board sorts courses into five columns: To download, To extract, To upload, In cloud and Archived. Drag a course to another column to change its status; moves can be undone. A coloured bar at the top shows how many courses are at each step.
  - Smooth scrolling with 480px asynchronous thumbnail caching and debounced search.
  - Smooth transitions for windows, menus and the sidebar; turn them off in Settings → Appearance.
  - Export/import `.zip` backups (`data.json` + `images/`) with Merge (deduplicates by course URL and cloud URL) and Replace All modes, fully backward-compatible with v1 backups.

- **v1.4 workflow**:
  - **Detail panel and sidebar**: click a course to see its cover, every link and password (one-click copy), local folder and purchase details on the right. The sidebar has quick views (wishlist, links expiring, to organize, needs files…), archive drives and tags. Check several courses to change their status, rate them, add tags, put them in a folder or move them to the recycle bin at once.
  - **Several cloud resources and your own archive**: besides the seller's link, keep your own archive link, link expiry dates and extra resources (brush packs, subtitle patches, a second share link).
  - **Local folder tools**: scan folder size, video count and file tree in the background (browse it even when the drive is unplugged); follow external drives when their letter changes; rename folders from a template; unpack with 7-Zip or Bandizip in one click, with the archive password filled in.
  - **Drag to Google Drive**: sign in to Google in the sidebar, then drag courses onto a Drive folder to upload them in the background. Interrupted uploads resume, and finished courses get their status and link updated. Signing in is optional.
  - **Upload with Rclone**: copy a ready `rclone copy` command, or upload in the background with progress and a log; finished courses get their status and archive path updated.
  - **Batch duplicate check and wishlist**: paste a seller's list to see what you already own, likely duplicates (matching across Traditional/Simplified Chinese, full/half width and URL variants), wishlist items and what you don't own yet. Mark a wishlist course as purchased in one step.
- **Backup steps**: every course card shows five steps (download, extract, upload, archive, two copies), so you can see what isn't backed up yet.
- **Sorting and filters**: sort by date added, modified or purchased, title, artist, rating, price or file size, drag courses into your own order, or shuffle them. Filter by rating, cover color (including any custom color), date added, file size and more.
- **My folders and ratings**: drag courses into folders in the sidebar; a course can be in several folders, and nothing moves on your disk. Rate each course from 1 to 5 stars.
- **Recycle bin**: deleted courses can be restored. Deleting for good asks first and makes a backup.
- **Library statistics**: bar charts for download status, watch progress, artists, tags, spending per year and storage used, with the key numbers always shown below the sidebar.
- **Make it yours**: click the heading to rename a view, and resize cards with the slider or Ctrl + mouse wheel. Cards and the detail panel list the main colors of each cover; click a color to find similar ones.
- **Themes and colors**: light, dark, high contrast or follow the system, plus five muted Morandi color families. Pick them in Settings → Appearance; they apply right away.
- **Course banner screenshot**: capture the course page's banner with its title and artist (1920 pixels wide) as the cover, and download it to your computer.
- **Description and syllabus snapshots**: when a course link is read, its description and syllabus are saved as plain text, so you can still read, copy and search them after the page is gone.
- **Library health check**: find missing folders, possible duplicate courses and unused images in the background, then fix them one by one or clean up in one step.
- **Glass effect**: switch the window to soft glass (wallpaper tint) or clear glass (shows what is behind it), with a transparency slider and a switch for Windows transparency effects. Needs Windows 11 22H2 or later.
- **English, Traditional Chinese or Simplified Chinese UI**: switch the language in Settings → General; it applies after a restart.
- **Start with Windows**: turn it on in Settings → General to open CourseShelf automatically after you sign in to Windows (off by default).
- **Quick tour and user guide**: a short tour points out the main areas the first time you open CourseShelf. Press `F1` to search the guide, and use “Show me” to see where a feature is.

### Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `F1` | Open the user guide |
| `Ctrl+N` | Add a new course |
| `Ctrl+V` | Quick-add from a copied course URL, Baidu/Google Drive share text, or clipboard image |
| `Ctrl+F` / `Ctrl+K` | Focus the search bar |
| `Ctrl+L` | Find courses, or go to the address box while viewing a page |
| `Ctrl+E` | Edit the selected course |
| `Ctrl+Shift+C` | Copy the selected course's cover image |
| `Ctrl+Z` | Undo a move on the board |
| `Ctrl+←` / `Ctrl+→` | Move the course to the next column on the board |
| `Ctrl+B` | Collapse or expand the sidebar |
| `Ctrl+I` | Show or hide the detail panel |
| `Ctrl+Shift+D` | Open the batch duplicate check |
| `Ctrl+A` | Select every course on the page |
| `F5` / `Ctrl+R` | Reload the library, or the page you are viewing |
| `Delete` | Move the selected course to the recycle bin |

---

## Download & Installation (Windows 10 / 11)

1. Go to the **GitHub Releases** page and download `CourseShelf-Setup-x.y.z.exe`.
2. Run the installer, choose a language (Traditional Chinese, Simplified Chinese or English), then set up Start Menu and optional Desktop shortcuts.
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

Requires **Python 3.11–3.13** (the FluentQt UI library doesn't support 3.14 or later yet):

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
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.2.0 installer\CourseShelf.iss
```

This produces `dist\CourseShelf-Setup-1.2.0.exe`. Pushing a `v*` git tag also triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to run tests, build the Windows `.exe` installer automatically, and publish it to GitHub Releases.

---

## Data Location & Backups

CourseShelf stores user data in `%APPDATA%\CourseShelf` (`C:\Users\<Username>\AppData\Roaming\CourseShelf`, also accessible via **Settings → Open Folder**):

- `courses.db` — SQLite database with schema versioning & automatic migrations
- `images/` — Resized cover images and `images/thumbs/` 480px cached thumbnails
- `settings.json` — Theme, view mode, and window geometry preferences
- `courseshelf.log` — Rotating application error log

**Privacy**: the app has no server of its own and does not track usage. See the [privacy policy](https://a097437.github.io/CourseShelf/en/privacy.html) for what is used after you sign in to Google.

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
- Third-party library licenses (PySide6 under LGPL-3.0, FluentQt, Pillow, platformdirs) are documented in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
