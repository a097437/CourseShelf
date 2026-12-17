"""將原創 SVG 圖示轉換為高品質 PNG 與多尺寸 Windows ICO 圖示，並同步至套件資源目錄。"""

from __future__ import annotations

import io
from pathlib import Path
import shutil
import sys

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def render_svg_to_pil(svg_path: Path, size: int) -> Image.Image:
    renderer = QSvgRenderer(str(svg_path))
    if not renderer.isValid():
        raise RuntimeError(f"無法載入 SVG 檔案：{svg_path}")

    qimg = QImage(QSize(size, size), QImage.Format.Format_ARGB32_Premultiplied)
    qimg.fill(Qt.GlobalColor.transparent)

    painter = QPainter(qimg)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    renderer.render(painter)
    painter.end()

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    qimg.save(buf, "PNG")
    buf.close()

    return Image.open(io.BytesIO(bytes(ba))).convert("RGBA")


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    _ = app

    project_root = Path(__file__).resolve().parent.parent
    svg_src = project_root / "assets" / "icon.svg"
    png_out = project_root / "assets" / "icon.png"
    ico_out = project_root / "assets" / "icon.ico"

    pkg_assets = project_root / "courseshelf" / "assets"
    pkg_assets.mkdir(parents=True, exist_ok=True)

    # 1. 產生 512x512 主 PNG
    master_img = render_svg_to_pil(svg_src, 512)
    master_img.save(png_out, format="PNG", optimize=True)

    # 2. 產生多解析度 Windows ICO（16, 24, 32, 48, 64, 128, 256）
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master_256 = render_svg_to_pil(svg_src, 256)
    master_256.save(ico_out, format="ICO", sizes=ico_sizes)

    # 3. 同步複製到 courseshelf/assets/ 供 python -m courseshelf 與打包執行期讀取
    for src_file in (svg_src, png_out, ico_out):
        shutil.copy2(src_file, pkg_assets / src_file.name)

    print(f"Generated: {png_out}, {ico_out}, and synced to {pkg_assets}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
