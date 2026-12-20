"""產生內含 3 筆虛構範例課程與原創示意封面的 sample/sample-backup.zip。"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from courseshelf.backup import export_backup_zip
from courseshelf.db import CourseDatabase
from courseshelf.image_store import ImageStore
from courseshelf.models import CourseInput


def _make_demo_cover(
    width: int,
    height: int,
    top_rgb: tuple[int, int, int],
    bottom_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
) -> Path:
    """繪製乾淨的原創幾何漸層 16:9 示意封面圖（不含任何第三方商標或字型相依）。"""
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)

    for y in range(height):
        t = y / max(1, height - 1)
        r = round(top_rgb[0] * (1 - t) + bottom_rgb[0] * t)
        g = round(top_rgb[1] * (1 - t) + bottom_rgb[1] * t)
        b = round(top_rgb[2] * (1 - t) + bottom_rgb[2] * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # 幾何裝飾圓與卡片框線
    draw.ellipse(
        [width * 0.58, -height * 0.25, width * 1.08, height * 0.75],
        fill=accent_rgb,
    )
    draw.rounded_rectangle(
        [48, 42, width - 48, height - 42],
        radius=22,
        outline=(255, 255, 255),
        width=3,
    )
    draw.rounded_rectangle(
        [88, height - 120, 340, height - 82],
        radius=10,
        fill=(255, 255, 255),
    )

    tmp = Path(tempfile.mktemp(suffix=".png"))
    img.save(tmp, format="PNG")
    return tmp


def main() -> int:
    sample_dir = PROJECT_ROOT / "sample"
    sample_dir.mkdir(parents=True, exist_ok=True)
    out_zip = sample_dir / "sample-backup.zip"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        db = CourseDatabase(tmp_path / "courses.db")
        img_store = ImageStore(tmp_path / "images")

        cover1_tmp = _make_demo_cover(1280, 720, (36, 76, 156), (22, 40, 88), (78, 205, 196))
        cover2_tmp = _make_demo_cover(1280, 720, (54, 102, 88), (26, 52, 48), (243, 193, 120))
        try:
            img1 = img_store.save_image_from_path(cover1_tmp)
            img2 = img_store.save_image_from_path(cover2_tmp)
        finally:
            cover1_tmp.unlink(missing_ok=True)
            cover2_tmp.unlink(missing_ok=True)

        db.add_course(
            CourseInput(
                title="光影與色彩敘事：數位插畫完整實戰",
                instructor="林語晴",
                url="https://academy.example.org/courses/light-and-color-storytelling",
                tags=["插畫", "色彩學", "光影構圖"],
                notes="第一章環境光筆記已整理完畢。\n重點練習：黃昏逆光與室內冷暖色溫對比。",
                image_filename=img1,
                price_amount=3280,
                price_currency="TWD",
                cloud_url="https://drive.google.com/drive/folders/1ExampleDemoFolderA",
                download_status="pending_upload",
                watch_status="watching",
                subtitle_type="zh_tw",
                has_assets=True,
            ),
            created_at="2026-02-10T09:30:00+00:00",
            updated_at="2026-02-12T14:20:00+00:00",
        )

        db.add_course(
            CourseInput(
                title="風格化 3D 場景建模與材質貼圖入門",
                instructor="佐藤健太",
                url="https://learn.example.com/courses/stylized-3d-environment",
                tags=["3D建模", "場景設計", "材質"],
                notes="已完成基礎方塊比例搭建（Blockout）。\n下週目標：完成屋頂瓦片與木紋程序化材質。",
                image_filename=img2,
                price_amount=399,
                price_currency="CNY",
                cloud_url="https://pan.baidu.com/s/1ExampleDemoBaiduB",
                cloud_passcode="a8f3",
                archive_password="demo-zip-password",
                download_status="dual_backup",
                watch_status="completed",
                subtitle_type="zh_cn",
                has_assets=True,
            ),
            created_at="2026-03-05T13:15:00+00:00",
            updated_at="2026-03-06T08:00:00+00:00",
        )

        # 第三門課刻意不附圖片，方便使用者一匯入就同時看到「講師名稱雜湊色塊」效果
        db.add_course(
            CourseInput(
                title="日系角色線稿與厚塗上色基礎班",
                instructor="陳柏翰",
                url="https://courses.example.net/character-illustration-basics",
                tags=["插畫", "角色設計", "厚塗"],
                notes="已收到百度分享連結，週末安排下載至外接硬碟。\n（此範例未附圖片，展示自動色塊封面效果）",
                image_filename="",
                price_amount=149,
                price_currency="USD",
                download_status="not_downloaded",
                watch_status="unwatched",
                subtitle_type="machine_zh",
                has_assets=False,
            ),
            created_at="2026-04-01T16:45:00+00:00",
            updated_at="2026-04-01T16:45:00+00:00",
        )

        count = export_backup_zip(db, img_store, out_zip)
        db.close()

    print(f"Generated sample backup ({count} courses): {out_zip}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
