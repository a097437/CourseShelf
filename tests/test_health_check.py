"""資料庫健檢：遺失或離線的資料夾、重複課程與孤兒圖片。"""

from __future__ import annotations

from itertools import combinations
import io
import os
from pathlib import Path
import time
import uuid

from PIL import Image
import pytest

from courseshelf import health_check
from courseshelf.health_check import (
    FolderIssueKind,
    HealthCancelled,
    HealthReport,
    HealthStage,
    OrphanStatus,
    check_folders,
    clean_orphan_images,
    find_duplicates,
    find_orphan_images,
    image_references,
    run_health_check,
)
from courseshelf.models import CourseInput
from courseshelf.volumes import VolumeInfo

BAIDU = "https://pan.baidu.com/s/1AbCdEfGhIjK"
DRIVE_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


@pytest.fixture
def add(db):
    def make(title: str, **fields):
        return db.add_course(CourseInput(title=title, **fields))

    return make


def _groups(db):
    found = find_duplicates(db.list_courses(), db.list_ignored_duplicates())
    return [(g.exact, sorted(c.title for c in g.courses)) for g in found]


def _png(color: str = "red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 18), color).save(out, "PNG")
    return out.getvalue()


def _age_all(image_store) -> None:
    old = time.time() - 3600
    for folder in (image_store.images_dir, image_store.thumbs_dir):
        for path in folder.iterdir():
            if path.is_file():
                os.utime(path, (old, old))


# ---- 資料夾 ----


def _unused_drive() -> str:
    for letter in "QRTUVWXYZ":
        if not os.path.exists(f"{letter}:\\"):
            return letter
    pytest.skip("沒有空的磁碟機代號")


def test_missing_folder_is_a_problem_but_offline_drive_is_not(add, db, tmp_path: Path) -> None:
    here = tmp_path / "在"
    here.mkdir()
    add("正常", local_folder=str(here))
    add("沒有綁定")
    add("不見了", local_folder=str(tmp_path / "改名前"))
    add("沒接上", local_folder=f"{_unused_drive()}:\\課程\\光影")
    issues = check_folders(db.list_courses(), volumes=[])
    assert [(i.course.title, i.kind) for i in issues] == [
        ("不見了", FolderIssueKind.MISSING),
        ("沒接上", FolderIssueKind.OFFLINE),
    ]
    assert [i.is_problem for i in issues] == [True, False]
    assert HealthReport(folders=issues).problem_count == 1


def test_recorded_drive_offline_relocated_or_folder_missing(add, db, tmp_path: Path) -> None:
    (tmp_path / "課程" / "光影").mkdir(parents=True)
    for title, relative in (("換代號", "課程/光影"), ("真的不見", "課程/沒有")):
        course = add(title, local_folder=str(tmp_path / "舊代號" / relative))
        db.set_folder_location(
            course.id, course.local_folder, volume_serial="ABCD1234", volume_label="課程碟", relative_path=relative
        )
    courses = db.list_courses()

    issues = check_folders(courses, volumes=[])
    assert {i.kind for i in issues} == {FolderIssueKind.OFFLINE}
    assert {i.volume_label for i in issues} == {"課程碟"}

    issues = check_folders(courses, volumes=[VolumeInfo(str(tmp_path), "ABCD1234", "課程碟")])
    assert {i.course.title: i.kind for i in issues} == {
        "換代號": FolderIssueKind.RELOCATED,
        "真的不見": FolderIssueKind.MISSING,
    }
    assert Path(issues[-1].new_path or issues[0].new_path) == tmp_path / "課程" / "光影"


def test_unreachable_share_is_tried_once(add, db, monkeypatch) -> None:
    tried = []
    monkeypatch.setattr(health_check, "_location_reachable", lambda folder: tried.append(folder))
    for i in range(5):
        add(f"網路{i}", local_folder=rf"\\nas\courses\{i}")
    issues = check_folders(db.list_courses(), volumes=[])
    assert [i.kind for i in issues] == [FolderIssueKind.OFFLINE] * 5 and len(tried) == 1


def test_unreadable_folder_is_not_reported_as_missing(add, db, monkeypatch) -> None:
    def denied(*_args, **_kwargs):
        raise PermissionError("裝置尚未就緒")

    monkeypatch.setattr(health_check, "locate_folder", denied)
    add("讀不到", local_folder="C:\\課程")
    assert [i.kind for i in check_folders(db.list_courses(), volumes=[])] == [FolderIssueKind.OFFLINE]


# ---- 重複課程 ----


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"url": "https://coloso.global/zh-TW/products/a-us?utm_source=x"}, {"url": "https://coloso.global/zh-TW/products/a-us/"}),
        ({"cloud_url": BAIDU + "?pwd=abcd"}, {"cloud_url": "https://pan.baidu.com/share/init?surl=AbCdEfGhIjK"}),
        (
            {"cloud_url": f"https://drive.google.com/open?id={DRIVE_ID}"},
            {"cloud_url": f"https://drive.google.com/file/d/{DRIVE_ID}/view?usp=sharing"},
        ),
    ],
)
def test_same_link_is_an_exact_duplicate(add, db, first, second) -> None:
    add("光影基礎", **first)
    add("完全不同的名字", **second)
    add("無關的課", url="https://example.com/other")
    assert _groups(db) == [(True, sorted(["光影基礎", "完全不同的名字"]))]


def test_site_home_page_and_different_ids_are_not_duplicates(add, db) -> None:
    add("水彩", url="https://coloso.global/")
    add("雕塑", url="https://coloso.global")
    add("剪輯", url="https://site.example/course?id=1")
    add("配樂", url="https://site.example/course?id=2")
    assert _groups(db) == []


def test_similar_titles_are_grouped(add, db) -> None:
    add("角色插畫的光影與色彩設計", instructor="Kim")
    add("角色插畫的光影與色彩設計（完整版）", instructor="Kim")
    add("角色插畫 光影與色彩設計", instructor="")
    add("3D 場景建模入門", instructor="Lee")
    [(exact, titles)] = _groups(db)
    assert not exact and len(titles) == 3 and "3D 場景建模入門" not in titles


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("角色插畫的光影設計 第1集", "角色插畫的光影設計 第2集"),
        ("角色插畫的光影設計 第一期", "角色插畫的光影設計 第二期"),
        ("角色插畫的光影設計（上集）", "角色插畫的光影設計（下集）"),
        ("角色插畫的光影設計 2024", "角色插畫的光影設計 2025"),
        ("角色插畫的光影設計 基礎", "角色插畫的光影設計 進階"),
        ("角色插畫的光影設計", "角色插畫的光影設計 2"),
    ],
)
def test_other_parts_of_a_series_are_not_duplicates(add, db, a: str, b: str) -> None:
    add(a, instructor="Kim")
    add(b, instructor="Kim")
    assert _groups(db) == []


def test_same_title_by_other_instructor_needs_a_closer_match(add, db) -> None:
    add("動漫角色插畫上色技巧", instructor="Kim")
    add("動漫角色插畫上色技法", instructor="Lee")
    assert _groups(db) == []
    add("動漫角色插畫上色技巧", instructor="Park")
    assert _groups(db) == [(False, ["動漫角色插畫上色技巧"] * 2)]


def test_ignored_pairs_stay_hidden_until_something_new_appears(add, db) -> None:
    ids = [add("角色插畫的光影", url="https://a.example/x").id, add("角色插畫的光影", url="https://a.example/x").id]
    assert len(_groups(db)) == 1
    db.ignore_duplicates(ids)
    assert _groups(db) == []
    add("角色插畫的光影", url="https://a.example/x")
    assert [len(titles) for _exact, titles in _groups(db)] == [3]
    db.ignore_duplicates([c.id for c in db.list_courses()])
    assert _groups(db) == []
    db.clear_ignored_duplicates()
    assert len(_groups(db)) == 1


def test_similar_pairs_match_the_plain_comparison(add, db) -> None:
    """倒排索引只是加速，結果要和逐一比對相同。"""
    from courseshelf.dup_checker import CourseIndex, name_similarity, normalize_name

    words = ["光影", "角色", "插畫", "背景", "色彩", "設計", "動畫", "構圖"]
    for i, (a, b, c) in enumerate(combinations(words, 3)):
        add(f"{a}{b}{c}課程", instructor=("Kim", "Lee")[i % 2])
    courses = db.list_courses()
    expected = {
        (i, j)
        for i, j in combinations(range(len(courses)), 2)
        if name_similarity(normalize_name(courses[i].title), normalize_name(courses[j].title))
        >= (0.5 if courses[i].instructor == courses[j].instructor else 0.7)
    }
    assert expected and {(i, j) for i, j, _s in CourseIndex(courses).similar_pairs(0.5, 0.7)} == expected


# ---- 孤兒圖片 ----


@pytest.fixture
def images(add, image_store):
    """一張有課程使用的封面、一張沒人用的封面（都有縮圖）。"""
    used = image_store.save_image_from_bytes(_png())
    orphan = image_store.save_image_from_bytes(_png("blue"))
    for name in (used, orphan):
        assert image_store.ensure_thumbnail(name)
    add("有封面", image_filename=used)
    _age_all(image_store)
    return used, orphan


def test_orphans_are_found_and_cleaned(images, db, image_store) -> None:
    used, orphan = images
    references = image_references(db.list_courses())
    found = find_orphan_images(image_store, references)
    assert {(f.path.name, f.is_thumb) for f in found} == {(orphan, False), (f"{Path(orphan).stem}.png", True)}
    report = HealthReport(orphans=found)
    assert report.reclaimable_bytes == sum(f.path.stat().st_size for f in found) > 0

    result = clean_orphan_images(image_store, found, references)
    assert (result.removed, result.failed) == (2, ()) and result.freed_bytes == report.reclaimable_bytes
    assert (image_store.images_dir / used).exists() and image_store.get_thumb_path(used).exists()
    assert find_orphan_images(image_store, references) == []


def test_recent_and_unknown_files_are_listed_but_never_deleted(image_store) -> None:
    image_store.thumbs_dir.mkdir(parents=True, exist_ok=True)
    recent = image_store.images_dir / f"{uuid.uuid4().hex}.png"
    mine = image_store.images_dir / "我的照片.jpg"
    notes = image_store.images_dir / f"{uuid.uuid4().hex}.txt"
    for path in (recent, mine, notes):
        path.write_bytes(b"x")
    old = time.time() - 3600
    for path in (mine, notes):
        os.utime(path, (old, old))
    found = find_orphan_images(image_store, frozenset())
    assert {f.path: f.status for f in found} == {
        recent: OrphanStatus.RECENT, mine: OrphanStatus.UNKNOWN, notes: OrphanStatus.UNKNOWN,
    }
    assert HealthReport(orphans=found).problem_count == 0
    assert clean_orphan_images(image_store, found, frozenset()).removed == 0
    assert recent.exists() and mine.exists() and notes.exists()


def test_image_used_after_the_scan_is_kept(images, add, db, image_store) -> None:
    _used, orphan = images
    found = find_orphan_images(image_store, image_references(db.list_courses()))
    add("後來才用到", image_filename=orphan)
    assert clean_orphan_images(image_store, found, image_references(db.list_courses())).removed == 0
    assert (image_store.images_dir / orphan).exists()


def test_file_in_use_is_skipped_and_reported(images, db, image_store, monkeypatch) -> None:
    _used, orphan = images
    references = image_references(db.list_courses())
    found = find_orphan_images(image_store, references)
    real_unlink = Path.unlink

    def unlink(path: Path, *args, **kwargs):
        if path.name == orphan and path.parent == image_store.images_dir:
            raise PermissionError("使用中")
        real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    result = clean_orphan_images(image_store, found, references)
    assert result.removed == 1 and [p.name for p in result.failed] == [orphan]


# ---- 整體 ----


def test_full_check_reports_progress_and_can_be_cancelled(images, add, db, image_store, tmp_path: Path) -> None:
    add("不見了", local_folder=str(tmp_path / "沒有"))
    add("同一門課", url="https://a.example/x")
    add("另一個名字", url="https://a.example/x")
    stages = []
    report = run_health_check(
        db.list_courses(), set(), image_store, progress=lambda stage, done, total: stages.append((stage, done, total))
    )
    assert (report.folder_problems, len(report.duplicates), len(report.removable)) == (1, 1, 2)
    assert report.problem_count == 4
    assert {s[0] for s in stages} == {HealthStage.FOLDERS, HealthStage.DUPLICATES}
    with pytest.raises(HealthCancelled):
        run_health_check(db.list_courses(), set(), image_store, cancel_requested=lambda: True)


def test_large_library_is_fast_enough(add, db, image_store) -> None:
    for i in range(600):
        add(f"插畫課程 {i:03d} 光影與色彩練習", instructor=f"講師{i % 40}", url=f"https://a.example/{i}")
    courses = db.list_courses()
    start = time.perf_counter()
    report = run_health_check(courses, set(), image_store)
    assert report.duplicates == [] and time.perf_counter() - start < 10
