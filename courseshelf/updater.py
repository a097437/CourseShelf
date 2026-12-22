"""GitHub Releases 最新版本檢查、安全下載校驗與一鍵啟動安裝升級模組。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from courseshelf import __version__
from courseshelf.i18n import LANG_ZH_CN, S, current_language
from courseshelf.models import UpdateCheckResult

GITHUB_REPO = "a097437/CourseShelf"
SIMPLIFIED_NOTES_HEADING = "## 简体中文"  # 發布說明裡，這個標題之後是簡體中文
GITHUB_RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
GITHUB_LATEST_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_LATEST_REDIRECT_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"

_VERSION_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+].+)?$", re.IGNORECASE)
_PRERELEASE_SUFFIX_RE = re.compile(r"^v?\d+(?:\.\d+){0,2}-([A-Za-z0-9._-]+)$")

_TRUSTED_HOST_SUFFIXES: tuple[str, ...] = (
    "github.com",
    "githubusercontent.com",
)


def normalize_version_str(version_str: str) -> str:
    """移除版本字串前後空白與開頭的 v/V。"""
    cleaned = (version_str or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:].strip()
    return cleaned


def parse_version_tuple(version_str: str) -> tuple[int, int, int, int]:
    """將語意化版本字串轉為可比較的整數元組 (major, minor, patch, is_stable)。

    例如：
      - "1.2.0"     -> (1, 2, 0, 1)
      - "v1.3.0"    -> (1, 3, 0, 1)
      - "1.3.0-dev" -> (1, 3, 0, 0)
    """
    cleaned = (version_str or "").strip()
    m = _VERSION_RE.match(cleaned)
    if not m:
        return (0, 0, 0, 0)
    major = int(m.group(1) or 0)
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    is_stable = 0 if _PRERELEASE_SUFFIX_RE.match(cleaned) else 1
    return (major, minor, patch, is_stable)


def is_newer_version(latest_version: str, current_version: str) -> bool:
    """判斷 latest_version 是否嚴格新於 current_version。"""
    latest_tuple = parse_version_tuple(latest_version)
    if latest_tuple == (0, 0, 0, 0):
        return False
    return latest_tuple > parse_version_tuple(current_version)


def is_trusted_update_url(url: str) -> bool:
    """驗證更新頁面或安裝檔下載網址是否為受信任的 GitHub HTTPS 來源。"""
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or not parts.hostname:
        return False
    host = parts.hostname.lower()
    return any(host == suffix or host.endswith("." + suffix) for suffix in _TRUSTED_HOST_SUFFIXES)


def _select_windows_installer_asset(assets: list[object]) -> tuple[str, str, int, str]:
    """從 GitHub Release assets 清單挑選 Windows 安裝檔 (.exe)。"""
    candidates: list[tuple[int, str, str, int, str]] = []
    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        dl_url = str(item.get("browser_download_url") or "").strip()
        if not name.lower().endswith(".exe") or not is_trusted_update_url(dl_url):
            continue
        size = int(item.get("size") or 0)
        digest = str(item.get("digest") or "").strip()
        sha256_hex = ""
        if digest.lower().startswith("sha256:"):
            sha256_hex = digest.split(":", 1)[1].strip().lower()
        priority = 0 if "courseshelf-setup" in name.lower() else 1
        candidates.append((priority, name, dl_url, size, sha256_hex))

    if not candidates:
        return ("", "", 0, "")
    candidates.sort(key=lambda x: x[0])
    _, name, dl_url, size, sha256_hex = candidates[0]
    return (name, dl_url, size, sha256_hex)


def _check_via_redirect_fallback(current_ver: str, timeout: float) -> UpdateCheckResult:
    """當 GitHub REST API 遭遇匿名速率限制 (403/429) 時，透過 releases/latest 轉址取得最新版號。"""
    req = Request(
        GITHUB_LATEST_REDIRECT_URL,
        headers={"User-Agent": f"CourseShelf/{current_ver}"},
    )
    with urlopen(req, timeout=timeout) as resp:
        final_url = str(resp.geturl() or "")

    marker = "/releases/tag/"
    if marker not in final_url:
        return UpdateCheckResult(
            current_version=current_ver,
            latest_version=current_ver,
            has_update=False,
            release_url=GITHUB_RELEASES_PAGE_URL,
        )

    raw_tag = final_url.split(marker, 1)[1].split("?", 1)[0].split("#", 1)[0].strip("/")
    latest_ver = normalize_version_str(raw_tag)
    if not latest_ver:
        return UpdateCheckResult(
            current_version=current_ver,
            error_message=S.err_update_redirect_version,
        )

    installer_name = f"CourseShelf-Setup-{latest_ver}.exe"
    installer_url = f"https://github.com/{GITHUB_REPO}/releases/download/{raw_tag}/{installer_name}"
    return UpdateCheckResult(
        current_version=current_ver,
        latest_version=latest_ver,
        has_update=is_newer_version(latest_ver, current_ver),
        release_url=final_url if is_trusted_update_url(final_url) else GITHUB_RELEASES_PAGE_URL,
        installer_url=installer_url,
        installer_name=installer_name,
    )


def check_latest_release(
    current_version: str = __version__,
    *,
    timeout: float = 8.0,
) -> UpdateCheckResult:
    """連線至 GitHub Releases 檢查是否有比 current_version 更新的正式版本。"""
    curr_clean = normalize_version_str(current_version) or current_version
    req = Request(
        GITHUB_LATEST_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"CourseShelf/{curr_clean}",
        },
    )

    try:
        with urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read(512_000)
        payload = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except HTTPError as exc:
        if exc.code in (403, 429):
            try:
                return _check_via_redirect_fallback(curr_clean, timeout)
            except Exception as fallback_exc:
                return UpdateCheckResult(
                    current_version=curr_clean,
                    error_message=S.err_update_rate_limited.format(error=fallback_exc),
                )
        if exc.code == 404:
            return UpdateCheckResult(
                current_version=curr_clean,
                latest_version=curr_clean,
                has_update=False,
                release_url=GITHUB_RELEASES_PAGE_URL,
            )
        return UpdateCheckResult(
            current_version=curr_clean,
            error_message=S.err_update_http.format(code=exc.code),
        )
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        return UpdateCheckResult(
            current_version=curr_clean,
            error_message=str(exc),
        )

    if not isinstance(payload, dict):
        return UpdateCheckResult(
            current_version=curr_clean,
            error_message=S.err_update_bad_payload,
        )

    raw_tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    latest_ver = normalize_version_str(raw_tag)
    if not latest_ver:
        return UpdateCheckResult(
            current_version=curr_clean,
            error_message=S.err_update_no_tag,
        )

    html_url = str(payload.get("html_url") or "").strip()
    if not is_trusted_update_url(html_url):
        html_url = GITHUB_RELEASES_PAGE_URL

    assets = payload.get("assets")
    inst_name, inst_url, inst_size, inst_sha256 = (
        _select_windows_installer_asset(assets) if isinstance(assets, list) else ("", "", 0, "")
    )

    return UpdateCheckResult(
        current_version=curr_clean,
        latest_version=latest_ver,
        has_update=is_newer_version(latest_ver, curr_clean),
        release_url=html_url,
        installer_url=inst_url,
        installer_name=inst_name,
        installer_size=inst_size,
        installer_sha256=inst_sha256,
        release_notes=str(payload.get("body") or "").strip(),
        published_at=str(payload.get("published_at") or "").strip(),
    )


def notes_for_language(notes: str) -> str:
    """發布說明有繁體與簡體兩段，只留下符合介面語言的那一段；舊版的說明只有繁體。"""
    traditional, heading, simplified = notes.partition(SIMPLIFIED_NOTES_HEADING)
    return (simplified if heading and current_language() == LANG_ZH_CN else traditional).strip()


def download_update_installer(
    update_info: UpdateCheckResult,
    dest_dir: Path | str | None = None,
    *,
    progress_callback: Callable[[int, int], None] | None = None,
    timeout: float = 30.0,
) -> Path:
    """下載新版 Windows 安裝程式 (.exe)，並驗證 PE 標頭、檔案大小與 SHA-256 雜湊值。"""
    if not is_trusted_update_url(update_info.installer_url):
        raise ValueError(S.err_update_unsafe_url)

    if dest_dir is None:
        target_dir = Path(tempfile.gettempdir()) / "CourseShelf_Updates"
    else:
        target_dir = Path(dest_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    raw_name = Path(update_info.installer_name or f"CourseShelf-Setup-{update_info.latest_version}.exe").name
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name)
    if not safe_name.lower().endswith(".exe"):
        safe_name += ".exe"

    final_path = target_dir / safe_name
    part_path = target_dir / f"{safe_name}.part"

    req = Request(
        update_info.installer_url,
        headers={"User-Agent": f"CourseShelf/{update_info.current_version}"},
    )

    hasher = hashlib.sha256()
    downloaded = 0
    first_chunk = b""

    try:
        with urlopen(req, timeout=timeout) as resp:
            header_len = resp.headers.get("Content-Length")
            total_bytes = int(header_len) if header_len and header_len.isdigit() else update_info.installer_size

            with part_path.open("wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if not first_chunk:
                        first_chunk = chunk[:4]
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_callback is not None:
                        progress_callback(downloaded, total_bytes)

        if downloaded < 1024 or not first_chunk.startswith(b"MZ"):
            raise ValueError(S.err_update_not_exe)

        if update_info.installer_size > 0 and downloaded != update_info.installer_size:
            raise ValueError(
                S.err_update_size.format(expected=update_info.installer_size, actual=downloaded)
            )

        if update_info.installer_sha256:
            actual_sha256 = hasher.hexdigest().lower()
            if actual_sha256 != update_info.installer_sha256.lower():
                raise ValueError(S.err_update_sha256)

        part_path.replace(final_path)
        return final_path
    except Exception:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass
        raise


def launch_installer_executable(installer_path: Path | str) -> None:
    """以獨立子行程啟動下載完成的 Inno Setup 安裝精靈。"""
    exe_path = Path(installer_path).resolve()
    if not exe_path.is_file() or exe_path.suffix.lower() != ".exe":
        raise ValueError(S.err_update_no_installer.format(path=exe_path))

    subprocess.Popen(
        [str(exe_path), "/CLOSEAPPLICATIONS"],
        cwd=str(exe_path.parent),
        close_fds=True,
    )
