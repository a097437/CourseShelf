"""搜尋與篩選不分繁體、簡體。"""

from __future__ import annotations

import pytest

from courseshelf.db import CourseDatabase
from courseshelf.dup_checker import normalize_name
from courseshelf.hanzi import _VARIANTS, fold, glob_pattern, has_variants
from courseshelf.models import CourseInput, CourseResource, CourseSnapshot, FolderScanResult
from courseshelf.ui.copy_select_dialog import CopySelectDialog
from courseshelf.ui.folder_tools import filter_tree_text


def _titles(db: CourseDatabase, keyword: str, **options) -> set[str]:
    return {c.title for c in db.list_courses(search=keyword, **options)}


def test_fold_and_table() -> None:
    assert fold("插畫 裡後髮發麼著 PSD") == fold("插画 里后发发么着 psd")
    assert all(fold(variant) == base for base, variants in _VARIANTS.items() for variant in variants)
    assert normalize_name("繪製細膩通透的動畫") == normalize_name("绘制细腻通透的动画")
    assert has_variants("画") and has_variants("畫") and not has_variants("PSD 100%")


@pytest.mark.parametrize("keyword", ["插畫", "插画"])
def test_title_and_tags_match_both_ways(db: CourseDatabase, keyword: str) -> None:
    db.add_course(CourseInput(title="少女插畫"))
    db.add_course(CourseInput(title="少女插画"))
    db.add_course(CourseInput(title="標籤甲", tags=["插畫"]))
    db.add_course(CourseInput(title="標籤乙", tags=["插画"]))
    db.add_course(CourseInput(title="攝影"))
    assert _titles(db, keyword) == {"少女插畫", "少女插画", "標籤甲", "標籤乙"}


def test_every_searched_field(db: CourseDatabase) -> None:
    fields = dict(
        instructor="陳繪師", notes="記得複習動態線條", local_folder="D:\\課程\\繪製", archive_url="gdrive:課程",
        purchase_channel="團購", archive_media_label="備份甲",
    )
    for name, value in fields.items():
        db.add_course(CourseInput(title=name, **{name: value}))
    db.add_course(CourseInput(title="resource", resources=[CourseResource(label="筆刷補丁", url="https://a.co/x")]))
    outline = db.add_course(CourseInput(title="outline", snapshot=CourseSnapshot("課程簡介", "第一章 骨骼與結構")))
    db.save_folder_scan(outline.id, FolderScanResult(0, 1, 0, "課程/\n  01 導論與準備.mp4"))
    for keyword, title in (
        ("陈绘师", "instructor"), ("复习动态", "notes"), ("绘制", "local_folder"), ("gdrive:课程", "archive_url"),
        ("团购", "purchase_channel"), ("备份甲", "archive_media_label"), ("笔刷补丁", "resource"),
        ("骨骼与结构", "outline"), ("导论与准备.MP4", "outline"),
    ):
        assert _titles(db, keyword) == {title}, keyword
    assert _titles(db, "骨骼与结构", search_outlines=False) == set()
    assert _titles(db, "导论与准备", search_snapshots=False) == set()


def test_wildcards_and_case_stay_literal(db: CourseDatabase) -> None:
    for title in ("畫*技", "畫好技", "[畫]a?", "動畫 PSD_100%", "動畫 psdx100"):
        db.add_course(CourseInput(title=title))
    assert _titles(db, "画*") == {"畫*技"}
    assert _titles(db, "[画]A?") == {"[畫]a?"}
    assert _titles(db, "动画 psd_100%") == {"動畫 PSD_100%"}
    assert _titles(db, "psd_") == {"動畫 PSD_100%"}
    assert glob_pattern("a]") == "*[aA]]*"


def test_picker_and_tree_filters(qapp, db: CourseDatabase) -> None:
    db.add_course(CourseInput(title="動畫製作"))
    db.add_course(CourseInput(title="摄影"))
    dlg = CopySelectDialog(db.list_courses(), set())
    dlg._apply_filter("动画")
    assert [i.text() for i in dlg._items() if not dlg.table.isRowHidden(i.row())] == ["動畫製作"]
    dlg.deleteLater()
    assert filter_tree_text("課/\n  動畫.mp4\n  攝影.mp4", "动画") == "課/\n  動畫.mp4"
