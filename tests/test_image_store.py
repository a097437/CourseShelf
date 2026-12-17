"""測試圖片儲存、超過 1600px 自動縮小、480px 縮圖快取、格式支援、舊檔清理與固定雜湊色塊。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
import pytest

from courseshelf.image_store import (
    MAX_IMAGE_WIDTH,
    THUMBNAIL_WIDTH,
    ImageStore,
    UnsupportedImageError,
    get_placeholder_info,
)


@pytest.mark.parametrize(
    ("fmt", "ext"),
    [
        ("JPEG", ".jpg"),
        ("PNG", ".png"),
        ("WEBP", ".webp"),
        ("GIF", ".gif"),
    ],
)
def test_supported_formats_and_thumbnail_cache(
    tmp_path: Path,
    image_store: ImageStore,
    fmt: str,
    ext: str,
) -> None:
    src = tmp_path / f"sample{ext}"
    img = Image.new("RGB", (960, 540), color=(60, 120, 200))
    img.save(src, format=fmt)

    saved_name = image_store.save_image_from_path(src)
    assert saved_name.endswith(ext)

    main_path = image_store.get_image_path(saved_name)
    thumb_path = image_store.get_thumb_path(saved_name)
    assert main_path is not None and main_path.is_file()
    assert thumb_path is not None and thumb_path.is_file()

    with Image.open(main_path) as m_img:
        assert m_img.size == (960, 540)
    with Image.open(thumb_path) as t_img:
        assert t_img.width == THUMBNAIL_WIDTH
        assert t_img.height == 270


def test_downscale_when_wider_than_1600px_and_delete_cleanup(
    tmp_path: Path,
    image_store: ImageStore,
) -> None:
    huge = tmp_path / "huge.png"
    Image.new("RGB", (2400, 1350), color=(180, 70, 90)).save(huge, format="PNG")

    saved_name = image_store.save_image_from_path(huge)
    main_path = image_store.get_image_path(saved_name)
    thumb_path = image_store.get_thumb_path(saved_name)
    assert main_path is not None and thumb_path is not None

    with Image.open(main_path) as m_img:
        assert m_img.width == MAX_IMAGE_WIDTH
        assert m_img.height == 900

    # 若快取縮圖被手動刪掉，ensure_thumbnail 應能自動重建
    thumb_path.unlink()
    assert image_store.get_thumb_path(saved_name) is None
    rebuilt = image_store.ensure_thumbnail(saved_name)
    assert rebuilt is not None and rebuilt.is_file()

    # 刪除圖片時應同時刪除主圖與快取縮圖
    image_store.delete_image(saved_name)
    assert not main_path.exists()
    assert not rebuilt.exists()


def test_invalid_image_rejected(image_store: ImageStore) -> None:
    with pytest.raises(UnsupportedImageError):
        image_store.save_image_from_bytes(b"not-an-image-payload")


def test_placeholder_deterministic_two_chars_and_hash_color() -> None:
    label1, color1 = get_placeholder_info("林語晴", "某門課")
    label2, color2 = get_placeholder_info("林語晴", "另一門課")
    assert label1 == "林語"
    assert color1 == color2
    assert color1.startswith("#") and len(color1) == 7

    latin_label, _ = get_placeholder_info("Kanda", "Illustration")
    assert latin_label == "Ka"

    fallback_label, _ = get_placeholder_info("", "光影構圖課")
    assert fallback_label == "光影"
