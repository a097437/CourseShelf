"""SQLite 資料庫存取、版本控制與結構遷移模組。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Callable

from courseshelf.models import (
    CURRENCY_PREFIXES,
    Course,
    CourseInput,
    DownloadStatus,
    SortOrder,
    TagCount,
    WatchStatus,
    format_price,
    normalize_currency,
    normalize_download_status,
    normalize_subtitle_type,
    normalize_watch_status,
)
from courseshelf.url_parser import normalize_cloud_url_for_compare, normalize_url_for_compare

MigrationFunc = Callable[[sqlite3.Connection], None]


def utc_now_iso() -> str:
    """回傳目前 UTC 時間的 ISO-8601 字串（秒級精度）。"""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_tag_list(tags: list[str]) -> list[str]:
    """清理並去除重複標籤（不分大小寫去重，保留首次輸入的大小寫與順序）。"""
    result: list[str] = []
    seen_lower: set[str] = set()
    for raw in tags:
        cleaned = raw.strip().lstrip("#").strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in seen_lower:
            seen_lower.add(key)
            result.append(cleaned)
    return result


def parse_tags_string(raw: str) -> list[str]:
    """將以半形或全形逗號分隔的標籤字串解析為去重清單。"""
    normalized_sep = raw.replace("，", ",").replace("、", ",")
    parts = normalized_sep.split(",")
    return normalize_tag_list(parts)


def _migration_001_initial(conn: sqlite3.Connection) -> None:
    """v1 初始資料庫結構：courses、tags 與多對多關聯表 course_tags。"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            instructor TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            normalized_url TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            image_filename TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE
        );

        CREATE TABLE IF NOT EXISTS course_tags (
            course_id INTEGER NOT NULL,
            tag_id INTEGER NOT NULL,
            PRIMARY KEY (course_id, tag_id),
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
            FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_courses_normalized_url ON courses(normalized_url);
        CREATE INDEX IF NOT EXISTS idx_courses_created_at ON courses(created_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS idx_courses_instructor ON courses(instructor COLLATE NOCASE);
        CREATE INDEX IF NOT EXISTS idx_courses_title ON courses(title COLLATE NOCASE);
        CREATE INDEX IF NOT EXISTS idx_course_tags_tag_id ON course_tags(tag_id);
        """
    )


def _migration_002_buyer_fields(conn: sqlite3.Connection) -> None:
    """v2 資料庫升級：新增購買價格、雲端連結／提取碼／解壓密碼、下載與觀看狀態、本機資料夾與屬性欄位。"""
    conn.executescript(
        """
        ALTER TABLE courses ADD COLUMN price_amount REAL DEFAULT NULL;
        ALTER TABLE courses ADD COLUMN price_currency TEXT NOT NULL DEFAULT 'TWD';
        ALTER TABLE courses ADD COLUMN cloud_url TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN normalized_cloud_url TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN cloud_passcode TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN archive_password TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN download_status TEXT NOT NULL DEFAULT 'not_downloaded';
        ALTER TABLE courses ADD COLUMN local_folder TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN watch_status TEXT NOT NULL DEFAULT 'unwatched';
        ALTER TABLE courses ADD COLUMN subtitle_type TEXT NOT NULL DEFAULT '';
        ALTER TABLE courses ADD COLUMN has_assets INTEGER NOT NULL DEFAULT 0;

        CREATE INDEX IF NOT EXISTS idx_courses_normalized_cloud_url ON courses(normalized_cloud_url);
        CREATE INDEX IF NOT EXISTS idx_courses_download_status ON courses(download_status);
        CREATE INDEX IF NOT EXISTS idx_courses_watch_status ON courses(watch_status);
        """
    )


MIGRATIONS: list[tuple[int, str, MigrationFunc]] = [
    (1, "Initial schema with courses, tags, and course_tags", _migration_001_initial),
    (2, "Add price, cloud download, local folder, and watch/attribute fields", _migration_002_buyer_fields),
]

CURRENT_SCHEMA_VERSION: int = MIGRATIONS[-1][0]


class CourseDatabase:
    """封裝 SQLite 連線、遷移與所有課程／標籤 CRUD 操作。"""

    def __init__(
        self,
        db_path: Path | str,
        migrations: list[tuple[int, str, MigrationFunc]] | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._migrations = migrations if migrations is not None else MIGRATIONS
        self._closed = False
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._configure_connection()
        self.apply_migrations()

    def _configure_connection(self) -> None:
        self._conn.execute("PRAGMA foreign_keys = ON;")
        if str(self.db_path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")

    def checkpoint_wal(self) -> None:
        """將 SQLite WAL 日誌強制完整寫回主資料庫檔案，確保升級或關閉時零資料遺失。"""
        if self._closed or self._conn is None or str(self.db_path) == ":memory:":
            return
        try:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except sqlite3.Error:
            pass

    def close(self) -> None:
        if self._closed:
            return
        if self._conn is not None:
            self.checkpoint_wal()
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
        self._closed = True

    def get_schema_version(self) -> int:
        row = self._conn.execute("PRAGMA user_version;").fetchone()
        return int(row[0]) if row else 0

    def apply_migrations(self) -> int:
        """依序套用尚未執行的資料庫遷移，並更新 PRAGMA user_version 與遷移紀錄表。"""
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    description TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                );
                """
            )
            current_ver = self.get_schema_version()
            for version, description, func in sorted(self._migrations, key=lambda item: item[0]):
                if version > current_ver:
                    func(self._conn)
                    self._conn.execute(
                        "INSERT OR REPLACE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                        (version, description, utc_now_iso()),
                    )
                    self._conn.execute(f"PRAGMA user_version = {int(version)};")
                    current_ver = version
        return self.get_schema_version()

    def list_migration_history(self) -> list[dict[str, object]]:
        rows = self._conn.execute(
            "SELECT version, description, applied_at FROM schema_migrations ORDER BY version ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # CRUD 操作
    # ------------------------------------------------------------------

    def add_course(
        self,
        data: CourseInput,
        *,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> Course:
        title = data.title.strip()
        if not title:
            raise ValueError("課程名稱為必填欄位。")

        instructor = data.instructor.strip()
        url = data.url.strip()
        normalized_url = normalize_url_for_compare(url)
        notes = data.notes.strip()
        image_filename = data.image_filename.strip()
        tags = normalize_tag_list(data.tags)

        price_amount = (
            max(0.0, round(float(data.price_amount), 2))
            if data.price_amount is not None
            else None
        )
        price_currency = normalize_currency(data.price_currency)
        cloud_url = data.cloud_url.strip()
        normalized_cloud_url = normalize_cloud_url_for_compare(cloud_url)
        cloud_passcode = data.cloud_passcode.strip()
        archive_password = data.archive_password.strip()
        download_status = normalize_download_status(data.download_status)
        local_folder = data.local_folder.strip()
        watch_status = normalize_watch_status(data.watch_status)
        subtitle_type = normalize_subtitle_type(data.subtitle_type)
        has_assets = 1 if data.has_assets else 0

        now = utc_now_iso()
        c_at = created_at or now
        u_at = updated_at or c_at

        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO courses (
                    title, instructor, url, normalized_url, notes, image_filename, created_at, updated_at,
                    price_amount, price_currency, cloud_url, normalized_cloud_url, cloud_passcode,
                    archive_password, download_status, local_folder, watch_status, subtitle_type, has_assets
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    instructor,
                    url,
                    normalized_url,
                    notes,
                    image_filename,
                    c_at,
                    u_at,
                    price_amount,
                    price_currency,
                    cloud_url,
                    normalized_cloud_url,
                    cloud_passcode,
                    archive_password,
                    download_status,
                    local_folder,
                    watch_status,
                    subtitle_type,
                    has_assets,
                ),
            )
            course_id = int(cur.lastrowid)
            self._set_course_tags(course_id, tags)

        course = self.get_course(course_id)
        assert course is not None
        return course

    def update_course(self, course_id: int, data: CourseInput) -> Course:
        title = data.title.strip()
        if not title:
            raise ValueError("課程名稱為必填欄位。")

        existing = self.get_course(course_id)
        if existing is None:
            raise KeyError(f"找不到 ID 為 {course_id} 的課程。")

        instructor = data.instructor.strip()
        url = data.url.strip()
        normalized_url = normalize_url_for_compare(url)
        notes = data.notes.strip()
        image_filename = data.image_filename.strip()
        tags = normalize_tag_list(data.tags)
        price_amount = (
            max(0.0, round(float(data.price_amount), 2))
            if data.price_amount is not None
            else None
        )
        price_currency = normalize_currency(data.price_currency)
        cloud_url = data.cloud_url.strip()
        normalized_cloud_url = normalize_cloud_url_for_compare(cloud_url)
        cloud_passcode = data.cloud_passcode.strip()
        archive_password = data.archive_password.strip()
        download_status = normalize_download_status(data.download_status)
        local_folder = data.local_folder.strip()
        watch_status = normalize_watch_status(data.watch_status)
        subtitle_type = normalize_subtitle_type(data.subtitle_type)
        has_assets = 1 if data.has_assets else 0
        u_at = utc_now_iso()

        with self._conn:
            self._conn.execute(
                """
                UPDATE courses
                SET title = ?,
                    instructor = ?,
                    url = ?,
                    normalized_url = ?,
                    notes = ?,
                    image_filename = ?,
                    updated_at = ?,
                    price_amount = ?,
                    price_currency = ?,
                    cloud_url = ?,
                    normalized_cloud_url = ?,
                    cloud_passcode = ?,
                    archive_password = ?,
                    download_status = ?,
                    local_folder = ?,
                    watch_status = ?,
                    subtitle_type = ?,
                    has_assets = ?
                WHERE id = ?
                """,
                (
                    title,
                    instructor,
                    url,
                    normalized_url,
                    notes,
                    image_filename,
                    u_at,
                    price_amount,
                    price_currency,
                    cloud_url,
                    normalized_cloud_url,
                    cloud_passcode,
                    archive_password,
                    download_status,
                    local_folder,
                    watch_status,
                    subtitle_type,
                    has_assets,
                    course_id,
                ),
            )
            self._set_course_tags(course_id, tags)
            self._prune_unused_tags()

        updated = self.get_course(course_id)
        assert updated is not None
        return updated

    def delete_course(self, course_id: int) -> Course | None:
        existing = self.get_course(course_id)
        if existing is None:
            return None
        with self._conn:
            self._conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
            self._prune_unused_tags()
        return existing

    def clear_all_courses(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM course_tags;")
            self._conn.execute("DELETE FROM courses;")
            self._conn.execute("DELETE FROM tags;")

    def get_course(self, course_id: int) -> Course | None:
        row = self._conn.execute(
            "SELECT * FROM courses WHERE id = ?",
            (course_id,),
        ).fetchone()
        if row is None:
            return None
        tags_map = self._fetch_tags_for_courses([course_id])
        return self._row_to_course(row, tags_map.get(course_id, []))

    def count_courses(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM courses").fetchone()
        return int(row[0]) if row else 0

    def find_duplicates_by_url(
        self,
        url: str,
        *,
        exclude_course_id: int | None = None,
    ) -> list[Course]:
        """依標準化網址尋找已存在的重複課程（忽略查詢參數與結尾斜線）。"""
        normalized = normalize_url_for_compare(url)
        if not normalized:
            return []

        if exclude_course_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM courses WHERE normalized_url = ? AND id != ? ORDER BY id ASC",
                (normalized, exclude_course_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM courses WHERE normalized_url = ? ORDER BY id ASC",
                (normalized,),
            ).fetchall()

        if not rows:
            return []
        ids = [int(r["id"]) for r in rows]
        tags_map = self._fetch_tags_for_courses(ids)
        return [self._row_to_course(r, tags_map.get(int(r["id"]), [])) for r in rows]

    def find_duplicates_by_cloud_url(
        self,
        cloud_url: str,
        *,
        exclude_course_id: int | None = None,
    ) -> list[Course]:
        """依標準化雲端下載連結（百度網盤／Google 雲端等）尋找重複課程。"""
        normalized = normalize_cloud_url_for_compare(cloud_url)
        if not normalized:
            return []

        if exclude_course_id is not None:
            rows = self._conn.execute(
                """
                SELECT * FROM courses
                WHERE (normalized_cloud_url = ? OR normalized_url = ?) AND id != ?
                ORDER BY id ASC
                """,
                (normalized, normalized, exclude_course_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM courses
                WHERE normalized_cloud_url = ? OR normalized_url = ?
                ORDER BY id ASC
                """,
                (normalized, normalized),
            ).fetchall()

        if not rows:
            return []
        ids = [int(r["id"]) for r in rows]
        tags_map = self._fetch_tags_for_courses(ids)
        return [self._row_to_course(r, tags_map.get(int(r["id"]), [])) for r in rows]

    def list_courses(
        self,
        *,
        search: str = "",
        selected_tags: list[str] | None = None,
        tag_match_all: bool = False,
        sort_order: SortOrder = SortOrder.RECENT,
        download_status: str | None = None,
        watch_status: str | None = None,
        subtitle_filter: str | None = None,
        has_assets_only: bool = False,
    ) -> list[Course]:
        """依搜尋關鍵字、多選標籤、下載／觀看／字幕／素材條件與排序方式查詢課程清單。

        預設多選標籤採聯集（點選多個分類標籤時顯示符合任一所選標籤的課程），
        亦可傳入 tag_match_all=True 改為交集篩選。
        """
        where_clauses: list[str] = []
        params: list[object] = []

        keyword = search.strip()
        if keyword:
            # 跳脫 LIKE 萬用字元，讓搜尋「100%」或「a_b」時是字面比對
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like_pattern = f"%{escaped}%"
            where_clauses.append(
                """
                (
                    c.title LIKE ? ESCAPE '\\'
                    OR c.instructor LIKE ? ESCAPE '\\'
                    OR c.notes LIKE ? ESCAPE '\\'
                    OR c.url LIKE ? ESCAPE '\\'
                    OR c.cloud_url LIKE ? ESCAPE '\\'
                    OR c.local_folder LIKE ? ESCAPE '\\'
                    OR EXISTS (
                        SELECT 1
                        FROM course_tags ct_s
                        JOIN tags t_s ON t_s.id = ct_s.tag_id
                        WHERE ct_s.course_id = c.id AND t_s.name LIKE ? ESCAPE '\\'
                    )
                )
                """
            )
            params.extend(
                [
                    like_pattern,
                    like_pattern,
                    like_pattern,
                    like_pattern,
                    like_pattern,
                    like_pattern,
                    like_pattern,
                ]
            )

        if download_status and download_status != "all":
            where_clauses.append("c.download_status = ?")
            params.append(download_status)

        if watch_status and watch_status != "all":
            where_clauses.append("c.watch_status = ?")
            params.append(watch_status)

        if subtitle_filter and subtitle_filter != "all":
            if subtitle_filter == "any_zh":
                where_clauses.append("c.subtitle_type IN ('zh_tw', 'zh_cn', 'machine_zh')")
            else:
                where_clauses.append("c.subtitle_type = ?")
                params.append(subtitle_filter)

        if has_assets_only:
            where_clauses.append("c.has_assets = 1")

        active_tags = normalize_tag_list(selected_tags or [])
        if active_tags:
            placeholders = ", ".join("?" for _ in active_tags)
            if tag_match_all and len(active_tags) > 1:
                where_clauses.append(
                    f"""
                    c.id IN (
                        SELECT ct_f.course_id
                        FROM course_tags ct_f
                        JOIN tags t_f ON t_f.id = ct_f.tag_id
                        WHERE t_f.name IN ({placeholders})
                        GROUP BY ct_f.course_id
                        HAVING COUNT(DISTINCT LOWER(t_f.name)) = ?
                    )
                    """
                )
                params.extend(active_tags)
                params.append(len(active_tags))
            else:
                where_clauses.append(
                    f"""
                    EXISTS (
                        SELECT 1
                        FROM course_tags ct_f
                        JOIN tags t_f ON t_f.id = ct_f.tag_id
                        WHERE ct_f.course_id = c.id AND t_f.name IN ({placeholders})
                    )
                    """
                )
                params.extend(active_tags)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        if sort_order == SortOrder.INSTRUCTOR_AZ:
            # 無講師名稱的課程排在有講師名稱之後，再依課名排序
            order_sql = """
                ORDER BY
                    CASE WHEN TRIM(c.instructor) = '' THEN 1 ELSE 0 END ASC,
                    c.instructor COLLATE NOCASE ASC,
                    c.title COLLATE NOCASE ASC,
                    c.id DESC
            """
        elif sort_order == SortOrder.TITLE:
            order_sql = "ORDER BY c.title COLLATE NOCASE ASC, c.id DESC"
        elif sort_order == SortOrder.PRICE_DESC:
            order_sql = """
                ORDER BY
                    CASE WHEN c.price_amount IS NULL THEN 1 ELSE 0 END ASC,
                    c.price_amount DESC,
                    c.id DESC
            """
        elif sort_order == SortOrder.PRICE_ASC:
            order_sql = """
                ORDER BY
                    CASE WHEN c.price_amount IS NULL THEN 1 ELSE 0 END ASC,
                    c.price_amount ASC,
                    c.id DESC
            """
        else:
            order_sql = "ORDER BY c.created_at DESC, c.id DESC"

        query = f"SELECT c.* FROM courses c {where_sql} {order_sql}"
        rows = self._conn.execute(query, params).fetchall()
        if not rows:
            return []

        course_ids = [int(r["id"]) for r in rows]
        tags_map = self._fetch_tags_for_courses(course_ids)
        return [self._row_to_course(r, tags_map.get(int(r["id"]), [])) for r in rows]

    def list_tag_counts(self) -> list[TagCount]:
        """取得所有使用中標籤與其課程數量（依課程數遞減、名稱遞增排序）。"""
        rows = self._conn.execute(
            """
            SELECT t.name AS name, COUNT(ct.course_id) AS cnt
            FROM tags t
            JOIN course_tags ct ON ct.tag_id = t.id
            GROUP BY t.id
            HAVING cnt > 0
            ORDER BY cnt DESC, t.name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [TagCount(name=str(r["name"]), count=int(r["cnt"])) for r in rows]

    def list_all_tag_names(self) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT t.name
            FROM tags t
            JOIN course_tags ct ON ct.tag_id = t.id
            ORDER BY t.name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [str(r["name"]) for r in rows]

    def list_all_instructors(self) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT instructor
            FROM courses
            WHERE TRIM(instructor) != ''
            ORDER BY instructor COLLATE NOCASE ASC
            """
        ).fetchall()
        return [str(r["instructor"]) for r in rows]

    # ------------------------------------------------------------------
    # 內部輔助方法
    # ------------------------------------------------------------------

    def _set_course_tags(self, course_id: int, tags: list[str]) -> None:
        self._conn.execute("DELETE FROM course_tags WHERE course_id = ?", (course_id,))
        for tag_name in tags:
            row = self._conn.execute(
                "SELECT id FROM tags WHERE name = ? COLLATE NOCASE",
                (tag_name,),
            ).fetchone()
            if row is not None:
                tag_id = int(row["id"])
            else:
                cur = self._conn.execute(
                    "INSERT INTO tags (name) VALUES (?)",
                    (tag_name,),
                )
                tag_id = int(cur.lastrowid)
            self._conn.execute(
                "INSERT OR IGNORE INTO course_tags (course_id, tag_id) VALUES (?, ?)",
                (course_id, tag_id),
            )

    def _prune_unused_tags(self) -> None:
        self._conn.execute(
            """
            DELETE FROM tags
            WHERE id NOT IN (SELECT DISTINCT tag_id FROM course_tags)
            """
        )

    def _fetch_tags_for_courses(self, course_ids: list[int]) -> dict[int, list[str]]:
        if not course_ids:
            return {}
        result: dict[int, list[str]] = {cid: [] for cid in course_ids}
        # SQLite 預設變數上限為 999～32766，分批查詢確保數千門課程也安全無虞
        chunk_size = 500
        for start in range(0, len(course_ids), chunk_size):
            chunk = course_ids[start : start + chunk_size]
            placeholders = ", ".join("?" for _ in chunk)
            rows = self._conn.execute(
                f"""
                SELECT ct.course_id AS course_id, t.name AS tag_name
                FROM course_tags ct
                JOIN tags t ON t.id = ct.tag_id
                WHERE ct.course_id IN ({placeholders})
                ORDER BY ct.rowid ASC
                """,
                chunk,
            ).fetchall()
            for r in rows:
                result[int(r["course_id"])].append(str(r["tag_name"]))
        return result

    @staticmethod
    def _row_to_course(row: sqlite3.Row, tags: list[str]) -> Course:
        keys = set(row.keys())
        raw_price = row["price_amount"] if "price_amount" in keys else None
        return Course(
            id=int(row["id"]),
            title=str(row["title"]),
            instructor=str(row["instructor"]),
            url=str(row["url"]),
            tags=list(tags),
            notes=str(row["notes"]),
            image_filename=str(row["image_filename"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            price_amount=float(raw_price) if raw_price is not None else None,
            price_currency=str(row["price_currency"]) if "price_currency" in keys else "TWD",
            cloud_url=str(row["cloud_url"]) if "cloud_url" in keys else "",
            cloud_passcode=str(row["cloud_passcode"]) if "cloud_passcode" in keys else "",
            archive_password=str(row["archive_password"]) if "archive_password" in keys else "",
            download_status=(
                str(row["download_status"])
                if "download_status" in keys
                else DownloadStatus.NOT_DOWNLOADED.value
            ),
            local_folder=str(row["local_folder"]) if "local_folder" in keys else "",
            watch_status=(
                str(row["watch_status"])
                if "watch_status" in keys
                else WatchStatus.UNWATCHED.value
            ),
            subtitle_type=str(row["subtitle_type"]) if "subtitle_type" in keys else "",
            has_assets=bool(row["has_assets"]) if "has_assets" in keys else False,
        )


def summarize_courses(courses: list[Course]) -> dict[str, object]:
    """統計指定課程清單的已下載數、已看完數與各幣別累計花費。"""
    downloaded_count = 0
    completed_count = 0
    spending: dict[str, float] = {}

    for c in courses:
        if c.download_status in (DownloadStatus.DOWNLOADED.value, DownloadStatus.ARCHIVED.value):
            downloaded_count += 1
        if c.watch_status == WatchStatus.COMPLETED.value:
            completed_count += 1
        if c.price_amount is not None and c.price_amount > 0:
            code = normalize_currency(c.price_currency)
            spending[code] = round(spending.get(code, 0.0) + float(c.price_amount), 2)

    return {
        "downloaded_count": downloaded_count,
        "completed_count": completed_count,
        "spending_by_currency": spending,
    }


def format_spending_summary(spending: dict[str, float]) -> str:
    """依固定幣別順序將累計花費格式化為精簡字串（例如：NT$ 12,800 · CN¥ 599）。"""
    parts: list[str] = []
    for code in CURRENCY_PREFIXES:
        total = spending.get(code, 0.0)
        if total > 0:
            parts.append(format_price(total, code))
    return " · ".join(parts)
