"""Windows 10/11 內建離線圖片文字辨識（Windows.Media.Ocr）與課程資訊抽取模組。

無須安裝額外龐大深度學習套件（維持安裝檔輕量），即可離線辨識課程截圖或宣傳圖中的
主標題、繪師／講師、分類標籤、價格與附贈素材資訊。
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from PIL import Image, UnidentifiedImageError

from courseshelf.i18n import S

from courseshelf.models import ImageOcrResult
from courseshelf.web_fetcher import (
    _ASSETS_HINT_RE,
    extract_artist_from_text,
    extract_price_from_text,
)

_CJK_CHAR = r"\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af"
_CJK_SPACE_CLEAN_RE = re.compile(rf"(?<=[{_CJK_CHAR}])\s+(?=[{_CJK_CHAR}])")
_CJK_PUNCT_LEFT_RE = re.compile(rf"(?<=[{_CJK_CHAR}])\s+(?=[，,、：:；;！!？?）\)】\]》])")
_CJK_PUNCT_RIGHT_RE = re.compile(rf"(?<=[，,、：:；;（\(【\[《])\s+(?=[{_CJK_CHAR}])")
_CJK_COMMA_NORMALIZE_RE = re.compile(rf"(?<=[{_CJK_CHAR}]),(?=[{_CJK_CHAR}])")

_NOISE_LINE_RE = re.compile(
    r"^(?:"
    r"https?[:/\\]|www\."
    r"|coloso\.?|class101\+?|wingfox|udemy|palmie|domestika|hahow|gumroad|booth|fast\s?campus"
    r"|購物車|登入|註冊|搜尋課程|課程類別|查看全部|無限次觀看|早鳥訂課|優惠券折扣|預訂課程|立即購買"
    r"|line|menu"
    r")$",
    re.IGNORECASE,
)

_URL_GARBLED_RE = re.compile(r"https?[:/v][c/]*[a-z0-9.\-_/&!]{6,}", re.IGNORECASE)

_KNOWN_CATEGORY_KEYWORDS: tuple[str, ...] = (
    "角色設計",
    "概念藝術",
    "場景插畫",
    "背景插畫",
    "人體插畫",
    "人體結構",
    "少女插畫",
    "插畫",
    "漫畫",
    "網漫",
    "2D動畫",
    "3D動畫",
    "動畫",
    "Live2D",
    "Blender",
    "ZBrush",
    "Unreal",
    "Unity",
    "Houdini",
    "3D建模",
    "3D",
    "VFX",
    "動態設計",
    "平面設計",
    "UI/UX",
    "遊戲設計",
    "攝影",
)

# 正規化同義分類（例如標題出現「少女插畫」時收斂為主分類「插畫」）
_CATEGORY_CANONICAL_MAP: dict[str, str] = {
    "少女插畫": "插畫",
}

_POWERSHELL_WINRT_OCR_SCRIPT = r"""
param([string]$ImagePath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

    $available = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
    $linesByLang = @{}
    $usedLangs = @()

    foreach ($lang in $available) {
        $tag = $lang.LanguageTag
        if ($tag -match '^(zh|ja|ko|en)') {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
            if ($null -ne $engine) {
                $usedLangs += $tag
                $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
                $items = @()
                foreach ($line in $res.Lines) {
                    $rects = @($line.Words | ForEach-Object { $_.BoundingRect })
                    $minY = if ($rects.Count -gt 0) { ($rects | Measure-Object -Property Y -Minimum).Minimum } else { 0 }
                    $maxH = if ($rects.Count -gt 0) { ($rects | Measure-Object -Property Height -Maximum).Maximum } else { 0 }
                    $items += @{
                        text = ($line.Text -replace '\s+', ' ').Trim()
                        y = [math]::Round($minY, 1)
                        h = [math]::Round($maxH, 1)
                    }
                }
                $linesByLang[$tag] = $items
            }
        }
    }

    if ($usedLangs.Count -eq 0) {
        $fallbackEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if ($null -ne $fallbackEngine) {
            $tag = $fallbackEngine.RecognizerLanguage.LanguageTag
            $usedLangs += $tag
            $res = Await ($fallbackEngine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $items = @()
            foreach ($line in $res.Lines) {
                $rects = @($line.Words | ForEach-Object { $_.BoundingRect })
                $minY = if ($rects.Count -gt 0) { ($rects | Measure-Object -Property Y -Minimum).Minimum } else { 0 }
                $maxH = if ($rects.Count -gt 0) { ($rects | Measure-Object -Property Height -Maximum).Maximum } else { 0 }
                $items += @{
                    text = ($line.Text -replace '\s+', ' ').Trim()
                    y = [math]::Round($minY, 1)
                    h = [math]::Round($maxH, 1)
                }
            }
            $linesByLang[$tag] = $items
        }
    }

    @{
        languages = $usedLangs
        width = $bitmap.PixelWidth
        height = $bitmap.PixelHeight
        results = $linesByLang
    } | ConvertTo-Json -Depth 6 -Compress
} finally {
    $stream.Dispose()
}
"""


def normalize_ocr_line_text(text: str) -> str:
    """清理 Windows OCR 在中日韓字元間自動插入的多餘空白。"""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    # 連續套用兩次以消除單字間連續空白
    for _ in range(2):
        cleaned = _CJK_SPACE_CLEAN_RE.sub("", cleaned)
    cleaned = _CJK_PUNCT_LEFT_RE.sub("", cleaned)
    cleaned = _CJK_PUNCT_RIGHT_RE.sub("", cleaned)
    cleaned = _CJK_COMMA_NORMALIZE_RE.sub("，", cleaned)
    return cleaned.strip()


def _is_noise_ocr_line(text: str) -> bool:
    cleaned = text.strip(" •·|｜-—_@©®")
    if len(cleaned) <= 1:
        return True
    if _NOISE_LINE_RE.match(cleaned):
        return True
    if _URL_GARBLED_RE.search(cleaned):
        return True
    return False


def _lang_priority_key(lang_tag: str) -> int:
    tl = lang_tag.lower()
    if "hant" in tl or tl in ("zh-tw", "zh-hk", "zh-mo"):
        return 0
    if tl.startswith("ja"):
        return 1
    if tl.startswith("ko"):
        return 2
    if "hans" in tl or tl.startswith("zh"):
        return 3
    if tl.startswith("en"):
        return 4
    return 5


def parse_ocr_lines_to_course_info(
    results_by_lang: dict[str, list[dict[str, Any]]],
    *,
    image_height: int = 0,
) -> ImageOcrResult:
    """純函式：將多語系 OCR 行座標與字高結構解析為課程標題、繪師、分類標籤、價格與素材。"""
    if not results_by_lang:
        return ImageOcrResult()

    normalized_by_lang: dict[str, list[dict[str, Any]]] = {}
    for lang, items in results_by_lang.items():
        valid_items: list[dict[str, Any]] = []
        for item in items:
            txt = normalize_ocr_line_text(str(item.get("text") or ""))
            if not txt or _is_noise_ocr_line(txt):
                continue
            valid_items.append(
                {
                    "text": txt,
                    "y": float(item.get("y") or 0.0),
                    "h": float(item.get("h") or 0.0),
                }
            )
        if valid_items:
            normalized_by_lang[lang] = valid_items

    if not normalized_by_lang:
        return ImageOcrResult()

    # 1. 繪師／講師：優先從英文引擎找（避免 CJK OCR 把 Illustrator 的 Ill 誤認成 lll），再找中日韓引擎
    instructor = ""
    en_first_langs = sorted(
        normalized_by_lang.keys(),
        key=lambda lg: (0 if lg.lower().startswith("en") else 1, _lang_priority_key(lg)),
    )
    for lang in en_first_langs:
        for item in normalized_by_lang[lang]:
            cand_txt = item["text"]
            # 修正常見 OCR 將開頭大寫 I 誤判為小寫 l（如 lllustrator -> Illustrator）
            cand_txt_fixed = re.sub(r"\b[lI1]{2}lustrator\b", "Illustrator", cand_txt)
            found = extract_artist_from_text(cand_txt_fixed)
            if found:
                instructor = found
                break
        if instructor:
            break

    # 2. 挑選最適合用來組合主標題的語系（依最大字高行字元數＋繁體中文優先權重）
    def _score_title_lang(lang: str) -> tuple[float, int]:
        lines = normalized_by_lang[lang]
        max_h = max((ln["h"] for ln in lines), default=0.0)
        big_chars = sum(len(ln["text"]) for ln in lines if ln["h"] >= max_h * 0.7)
        bonus = 1.25 if _lang_priority_key(lang) == 0 else 1.0
        return (big_chars * max_h * bonus, -_lang_priority_key(lang))

    primary_lang = max(normalized_by_lang.keys(), key=_score_title_lang)
    primary_lines = sorted(normalized_by_lang[primary_lang], key=lambda x: x["y"])

    # 排除極小字且位於最頂部導覽列（top 13%）或最底部（bottom 9%）的雜訊行（若中間有更大字體）
    global_max_h = max((ln["h"] for ln in primary_lines), default=0.0)
    body_candidates = [
        ln
        for ln in primary_lines
        if not (
            image_height > 200
            and ln["h"] < global_max_h * 0.65
            and (ln["y"] < image_height * 0.13 or ln["y"] > image_height * 0.91)
        )
    ]
    if not body_candidates:
        body_candidates = primary_lines

    max_h = max((ln["h"] for ln in body_candidates), default=0.0)
    big_lines = [
        ln
        for ln in body_candidates
        if ln["h"] >= max_h * 0.68 and not extract_artist_from_text(
            re.sub(r"\b[lI1]{2}lustrator\b", "Illustrator", ln["text"])
        )
    ]
    if not big_lines:
        big_lines = body_candidates[:1]

    # 將垂直相鄰的大字行合併為完整主標題（例如兩行折行的長標題）
    title_cluster: list[dict[str, Any]] = [big_lines[0]]
    for ln in big_lines[1:]:
        prev = title_cluster[-1]
        gap = ln["y"] - (prev["y"] + prev["h"])
        if gap <= max_h * 1.6:
            title_cluster.append(ln)
        else:
            break

    joined_parts: list[str] = []
    for part_item in title_cluster:
        t = part_item["text"].strip()
        if joined_parts:
            prev_char = joined_parts[-1][-1]
            next_char = t[0]
            if re.match(rf"[{_CJK_CHAR}]", prev_char) and re.match(rf"[{_CJK_CHAR}]", next_char):
                joined_parts.append(t)
            elif re.match(r"[，、：:（\(]", prev_char):
                joined_parts.append(t)
            else:
                joined_parts.append(" " + t)
        else:
            joined_parts.append(t)
    title = "".join(joined_parts).strip()

    # 3. 彙整全部可讀文字（供分類標籤、價格、素材與原始文字預覽）
    ordered_langs = sorted(normalized_by_lang.keys(), key=_lang_priority_key)
    all_texts: list[str] = []
    seen_lower: set[str] = set()
    for lg in ordered_langs:
        for ln in normalized_by_lang[lg]:
            cf = ln["text"].casefold()
            if cf not in seen_lower:
                seen_lower.add(cf)
                all_texts.append(ln["text"])
    combined_text = "\n".join(all_texts)

    # 4. 分類標籤：比對精簡分類詞庫（最多 2 個主／子分類，保持左側標籤欄乾淨）
    matched_tags: list[str] = []
    for kw in _KNOWN_CATEGORY_KEYWORDS:
        if re.search(re.escape(kw), combined_text, flags=re.IGNORECASE):
            canonical = _CATEGORY_CANONICAL_MAP.get(kw, kw)
            if canonical not in matched_tags:
                matched_tags.append(canonical)
            if len(matched_tags) >= 2:
                break

    # 5. 價格與素材偵測
    price_amount, price_currency = extract_price_from_text(combined_text)
    has_assets: bool | None = True if _ASSETS_HINT_RE.search(combined_text) else None

    return ImageOcrResult(
        title=title,
        instructor=instructor,
        tags=tuple(matched_tags),
        price_amount=price_amount,
        price_currency=price_currency,
        has_assets=has_assets,
        raw_text=combined_text,
    )


def recognize_course_info_from_image_bytes(
    image_bytes: bytes,
    *,
    timeout: float = 15.0,
) -> ImageOcrResult:
    """使用 Windows 10/11 內建離線 OCR 引擎辨識圖片中的課程標題、繪師、分類標籤等資訊。"""
    if not image_bytes:
        return ImageOcrResult(error_message=S.err_ocr_empty)

    powershell_exe = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell_exe:
        return ImageOcrResult(error_message=S.err_ocr_no_powershell)

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            # 若圖片較小（例如一般螢幕截圖），放大 2 倍能顯著提升小字分類與繪師名稱的 OCR 準確率
            if rgb.width < 1600 and (rgb.width * rgb.height) < 3_500_000:
                rgb = rgb.resize((rgb.width * 2, rgb.height * 2), Image.Resampling.LANCZOS)

            with tempfile.TemporaryDirectory(prefix="courseshelf_ocr_") as tmpdir:
                tmp_path = Path(tmpdir)
                img_file = tmp_path / "ocr_input.png"
                ps1_file = tmp_path / "run_ocr.ps1"
                rgb.save(img_file, format="PNG")
                ps1_file.write_text(_POWERSHELL_WINRT_OCR_SCRIPT, encoding="utf-8-sig")

                proc = subprocess.run(
                    [
                        powershell_exe,
                        "-NoProfile",
                        "-NonInteractive",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ps1_file),
                        "-ImagePath",
                        str(img_file),
                    ],
                    capture_output=True,
                    timeout=timeout,
                    creationflags=creationflags,
                )

                if proc.returncode != 0 or not proc.stdout:
                    err = (
                        proc.stderr.decode("utf-8", errors="replace").strip()
                        if proc.stderr
                        else S.err_ocr_failed
                    )
                    return ImageOcrResult(error_message=err[:200])

                payload = json.loads(proc.stdout.decode("utf-8", errors="replace").strip())
                results_map = payload.get("results") or {}
                img_h = int(payload.get("height") or rgb.height)
                if not isinstance(results_map, dict):
                    return ImageOcrResult()
                return parse_ocr_lines_to_course_info(results_map, image_height=img_h)
    except (UnidentifiedImageError, subprocess.SubprocessError, OSError, ValueError) as exc:
        return ImageOcrResult(error_message=str(exc)[:200])
