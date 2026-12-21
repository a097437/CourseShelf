"""將課程清單匯出為純文字格式（支援「網址與標題」與「百度網盤／雲端與標題」兩種一鍵複製模式）。"""

from __future__ import annotations

from courseshelf.i18n import S
from courseshelf.models import CopyListMode, Course


def format_single_course_header(course: Course) -> str:
    """產出乾淨版標題行：「繪師｜課程標題」（若未填繪師則僅顯示課程標題，不含價格與標籤）。"""
    instructor = course.instructor.strip()
    title = course.title.strip()
    if instructor:
        return f"{instructor}{S.fmt_name_separator}{title}"
    return title


def format_single_course_cloud_line(course: Course) -> str:
    """產出雲端連結行：若有連結則自動附上提取碼與解壓密碼；未填寫則顯示「（無雲端連結）」。"""
    cloud_url = course.cloud_url.strip()
    if not cloud_url:
        return S.copy_no_cloud_url

    parts = [cloud_url]
    passcode = course.cloud_passcode.strip()
    if passcode:
        parts.append(S.copy_passcode_part.format(code=passcode))
    archive_pwd = course.archive_password.strip()
    if archive_pwd:
        parts.append(S.copy_archive_pwd_part.format(pwd=archive_pwd))
    return " ".join(parts)


def format_courses_as_text(
    courses: list[Course],
    mode: CopyListMode = CopyListMode.URL_AND_TITLE,
) -> str:
    """將課程清單轉為純文字。

    - CopyListMode.URL_AND_TITLE（「網址與標題」）：
        第一行：繪師｜課程標題
        第二行：課程網址（未填則顯示「（無網址）」）
    - CopyListMode.CLOUD_AND_TITLE（「百度網盤與標題」）：
        第一行：繪師｜課程標題
        第二行：百度網盤／雲端連結（自動附上提取碼與解壓密碼；未填則顯示「（無雲端連結）」）
    """
    blocks: list[str] = []
    for course in courses:
        line1 = format_single_course_header(course)
        if mode == CopyListMode.CLOUD_AND_TITLE:
            line2 = format_single_course_cloud_line(course)
        else:
            url = course.url.strip()
            line2 = url if url else S.copy_no_url
        blocks.append(f"{line1}\n{line2}")

    return "\n\n".join(blocks)
