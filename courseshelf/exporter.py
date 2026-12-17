"""將課程清單匯出為純文字格式（供複製清單至剪貼簿使用）。"""

from __future__ import annotations

from courseshelf.i18n import S
from courseshelf.models import Course, format_price


def format_courses_as_text(courses: list[Course]) -> str:
    """將課程清單轉為純文字。

    每門課格式：
    第一行：「講師｜課名（價格）　#標籤」
    下一行：網址
    """
    blocks: list[str] = []
    for course in courses:
        instructor = course.instructor.strip() or S.card_no_instructor
        title = course.title.strip()
        price_str = format_price(course.price_amount, course.price_currency)
        title_with_price = f"{title}（{price_str}）" if price_str else title
        if course.tags:
            tags_part = " ".join(f"#{t}" for t in course.tags)
            line1 = f"{instructor}｜{title_with_price}\u3000{tags_part}"
        else:
            line1 = f"{instructor}｜{title_with_price}"

        line2 = course.url.strip()
        blocks.append(f"{line1}\n{line2}")

    return "\n\n".join(blocks)
