"""SQLite 資料庫存取、版本控制與結構遷移模組。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from hashlib import blake2b
from itertools import combinations
import json
from pathlib import Path
import sqlite3
from typing import Callable, Iterable

from courseshelf.cover_colors import palette_matches, parse_palette
from courseshelf.gdrive import folder_id_of
from courseshelf.hanzi import glob_pattern, has_variants
from courseshelf.i18n import S
from courseshelf.models import (
    CLOUD_ARCHIVED_STATUSES,
    CURRENCY_PREFIXES,
    DESCENDING_SORTS,
    DOWNLOADED_STATUSES,
    EXPIRY_WARN_DAYS,
    NEEDS_REFILL_STATUSES,
    NOT_YET_DOWNLOADED_STATUSES,
    PENDING_WORK_STATUSES,
    Course,
    CourseInput,
    CourseResource,
    CourseSnapshot,
    DownloadStatus,
    Folder,
    FolderScanResult,
    IntegrityStatus,
    Ownership,
    QuickStats,
    QuickViewCounts,
    SortOrder,
    TagCount,
    WatchStatus,
    format_price,
    normalize_currency,
    normalize_download_status,
    normalize_integrity_status,
    normalize_iso_date,
    normalize_ownership,
    normalize_rating,
    normalize_subtitle_type,
    normalize_watch_status,
    status_after_cloud_upload,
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


# v3 新增的課程欄位（名稱, 欄位宣告）
_V3_COURSE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("archive_url", "TEXT NOT NULL DEFAULT ''"),
    ("source_expires_on", "TEXT NOT NULL DEFAULT ''"),
    ("ownership", "TEXT NOT NULL DEFAULT 'owned'"),
    ("purchase_channel", "TEXT NOT NULL DEFAULT ''"),
    ("purchase_date", "TEXT NOT NULL DEFAULT ''"),
    ("integrity_status", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("archive_media_label", "TEXT NOT NULL DEFAULT ''"),
    ("local_volume_serial", "TEXT NOT NULL DEFAULT ''"),
    ("local_volume_label", "TEXT NOT NULL DEFAULT ''"),
    ("local_relative_path", "TEXT NOT NULL DEFAULT ''"),
    ("folder_size_bytes", "INTEGER DEFAULT NULL"),
    ("folder_video_count", "INTEGER DEFAULT NULL"),
    ("folder_has_archives", "INTEGER NOT NULL DEFAULT 0"),
    ("folder_scanned_at", "TEXT NOT NULL DEFAULT ''"),
)


def _existing_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column_if_missing(conn: sqlite3.Connection, table: str, name: str, decl: str) -> None:
    if name not in _existing_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def ensure_snapshot_fts(conn: sqlite3.Connection) -> bool:
    """建立目錄樹快照的 FTS5 trigram 全文索引（支援中文子字串搜尋）。

    SQLite 不支援 FTS5 或 trigram 時回傳 False，搜尋改用一般 LIKE。
    """
    try:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS folder_snapshot_fts USING fts5(
                tree_text,
                content='course_folder_snapshots',
                content_rowid='course_id',
                tokenize='trigram'
            )
            """
        )
    except sqlite3.OperationalError:
        return False
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS folder_snapshots_ai AFTER INSERT ON course_folder_snapshots BEGIN
            INSERT INTO folder_snapshot_fts(rowid, tree_text) VALUES (new.course_id, new.tree_text);
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS folder_snapshots_ad AFTER DELETE ON course_folder_snapshots BEGIN
            INSERT INTO folder_snapshot_fts(folder_snapshot_fts, rowid, tree_text)
            VALUES ('delete', old.course_id, old.tree_text);
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS folder_snapshots_au AFTER UPDATE ON course_folder_snapshots BEGIN
            INSERT INTO folder_snapshot_fts(folder_snapshot_fts, rowid, tree_text)
            VALUES ('delete', old.course_id, old.tree_text);
            INSERT INTO folder_snapshot_fts(rowid, tree_text) VALUES (new.course_id, new.tree_text);
        END
        """
    )
    # 既有快照（例如之前不支援 FTS5 時寫入的）補建索引
    conn.execute("INSERT INTO folder_snapshot_fts(folder_snapshot_fts) VALUES ('rebuild')")
    return True


def _migration_003_workflow(conn: sqlite3.Connection) -> None:
    """v3：雙軌連結與多組資源、處理管線、來源效期、願望清單、售後追蹤、硬碟歸檔與目錄樹快照。

    冪等：欄位已存在就略過，資料表與索引皆使用 IF NOT EXISTS，可安全重複執行。
    """
    for name, decl in _V3_COURSE_COLUMNS:
        _add_column_if_missing(conn, "courses", name, decl)

    # 舊版下載狀態對應到新的處理管線
    conn.execute(
        "UPDATE courses SET download_status = ? WHERE download_status = 'downloaded'",
        (DownloadStatus.PENDING_EXTRACT.value,),
    )
    conn.execute(
        "UPDATE courses SET download_status = ? WHERE download_status = 'archived'",
        (DownloadStatus.ARCHIVED_HDD.value,),
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS course_resources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_id INTEGER NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            label TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            normalized_url TEXT NOT NULL DEFAULT '',
            passcode TEXT NOT NULL DEFAULT '',
            archive_password TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_course_resources_course ON course_resources(course_id, sort_order)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_course_resources_normalized_url ON course_resources(normalized_url)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS course_folder_snapshots (
            course_id INTEGER PRIMARY KEY,
            tree_text TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
        )
        """
    )
    for index_sql in (
        "CREATE INDEX IF NOT EXISTS idx_courses_ownership ON courses(ownership)",
        "CREATE INDEX IF NOT EXISTS idx_courses_integrity ON courses(integrity_status)",
        "CREATE INDEX IF NOT EXISTS idx_courses_media_label ON courses(archive_media_label COLLATE NOCASE)",
        "CREATE INDEX IF NOT EXISTS idx_courses_expires ON courses(source_expires_on)",
    ):
        conn.execute(index_sql)
    ensure_snapshot_fts(conn)


def ensure_outline_fts(conn: sqlite3.Connection) -> bool:
    """建立課程介紹與大綱的 FTS5 trigram 全文索引；SQLite 不支援時回傳 False，搜尋改用一般 LIKE。"""
    try:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS course_web_snapshot_fts USING fts5(
                description,
                syllabus,
                content='course_web_snapshots',
                content_rowid='course_id',
                tokenize='trigram'
            )
            """
        )
    except sqlite3.OperationalError:
        return False
    add_new = (
        "INSERT INTO course_web_snapshot_fts(rowid, description, syllabus) "
        "VALUES (new.course_id, new.description, new.syllabus);"
    )
    drop_old = (
        "INSERT INTO course_web_snapshot_fts(course_web_snapshot_fts, rowid, description, syllabus) "
        "VALUES ('delete', old.course_id, old.description, old.syllabus);"
    )
    for name, event, body in (
        ("course_web_snapshots_ai", "INSERT", add_new),
        ("course_web_snapshots_ad", "DELETE", drop_old),
        ("course_web_snapshots_au", "UPDATE", f"{drop_old} {add_new}"),
    ):
        conn.execute(
            f"CREATE TRIGGER IF NOT EXISTS {name} AFTER {event} ON course_web_snapshots BEGIN {body} END"
        )
    conn.execute("INSERT INTO course_web_snapshot_fts(course_web_snapshot_fts) VALUES ('rebuild')")
    return True


def _migration_004_outlines_and_ignores(conn: sqlite3.Connection) -> None:
    """v4：課程介紹與大綱快照、確認非重複的課程配對。只新增資料表，可安全重複執行。"""
    # 長文字放在獨立資料表，載入課程清單時才不必一起讀出來
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS course_web_snapshots (
            course_id INTEGER PRIMARY KEY,
            description TEXT NOT NULL DEFAULT '',
            syllabus TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            captured_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
        )
        """
    )
    # 編號小的固定放前面，同一對課程只會有一筆
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS duplicate_ignores (
            course_id_a INTEGER NOT NULL,
            course_id_b INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (course_id_a, course_id_b),
            CHECK (course_id_a < course_id_b),
            FOREIGN KEY (course_id_a) REFERENCES courses(id) ON DELETE CASCADE,
            FOREIGN KEY (course_id_b) REFERENCES courses(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_duplicate_ignores_b ON duplicate_ignores(course_id_b)")
    ensure_outline_fts(conn)


def _migration_005_library_tools(conn: sqlite3.Connection) -> None:
    """v5：評分、手動排序、回收桶、課程資料夾與封面主色。只新增欄位與資料表，可安全重複執行。"""
    for name, decl in (
        ("rating", "INTEGER NOT NULL DEFAULT 0"),
        ("manual_order", "INTEGER NOT NULL DEFAULT 0"),
        ("deleted_at", "TEXT NOT NULL DEFAULT ''"),
    ):
        _add_column_if_missing(conn, "courses", name, decl)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS course_folders (
            folder_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            PRIMARY KEY (folder_id, course_id),
            FOREIGN KEY (folder_id) REFERENCES folders(id) ON DELETE CASCADE,
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
        )
        """
    )
    # 主色只跟圖片檔案有關，可以隨時重算，所以不放進備份
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cover_colors (
            image_filename TEXT PRIMARY KEY,
            palette TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_course_folders_course ON course_folders(course_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_courses_deleted ON courses(deleted_at)")


MIGRATIONS: list[tuple[int, str, MigrationFunc]] = [
    (1, "Initial schema with courses, tags, and course_tags", _migration_001_initial),
    (2, "Add price, cloud download, local folder, and watch/attribute fields", _migration_002_buyer_fields),
    (3, "Workflow: resources, pipeline, expiry, wishlist, integrity, media and folder snapshots", _migration_003_workflow),
    (4, "Course outline snapshots and confirmed non-duplicate pairs", _migration_004_outlines_and_ignores),
    (5, "Ratings, manual order, trash, folders and cover colors", _migration_005_library_tools),
]

PRE_MIGRATION_BACKUP_GLOB = "pre-migration-*.sqlite"
PRE_MIGRATION_BACKUP_KEEP = 5

# 快速檢視（左側欄）的識別字
QUICK_VIEW_ALL = "all"
QUICK_VIEW_BOARD = "board"
QUICK_VIEW_BROWSER = "browser"  # 找課程：清單維持全部課程，畫面換成瀏覽器
QUICK_VIEW_WISHLIST = "wishlist"
QUICK_VIEW_EXPIRING = "expiring"
QUICK_VIEW_PENDING_WORK = "pending_work"
QUICK_VIEW_NEEDS_REFILL = "needs_refill"
QUICK_VIEW_CLOUD = "cloud"
QUICK_VIEW_TRASH = "trash"

FOLDER_NONE = 0  # 篩選「還沒放進任何資料夾」的課程

# 加入時間與檔案大小的篩選值
ADDED_TODAY = "today"
ADDED_WEEK = "7d"
ADDED_MONTH = "30d"
ADDED_YEAR = "year"
SIZE_UNKNOWN = "unknown"
SIZE_SMALL = "small"
SIZE_MEDIUM = "medium"
SIZE_LARGE = "large"
_GIB = 1024**3
_SIZE_SQL = {
    SIZE_UNKNOWN: "c.folder_size_bytes IS NULL",
    SIZE_SMALL: f"c.folder_size_bytes < {5 * _GIB}",
    SIZE_MEDIUM: f"c.folder_size_bytes >= {5 * _GIB} AND c.folder_size_bytes < {20 * _GIB}",
    SIZE_LARGE: f"c.folder_size_bytes >= {20 * _GIB}",
}


def _added_since(value: str, today: date | None) -> str:
    """加入時間篩選的起點，換算成和資料庫相同的 UTC 字串。"""
    day = today or date.today()
    if value == ADDED_YEAR:
        day = day.replace(month=1, day=1)
    else:
        day -= timedelta(days={ADDED_WEEK: 6, ADDED_MONTH: 29}.get(value, 0))
    return datetime.combine(day, time()).astimezone(timezone.utc).isoformat()


# 排序欄位（SQL 運算式, 沒有資料的條件）；沒有資料的課程不論升降冪都排最後
_SORT_SQL: dict[SortOrder, tuple[str, str]] = {
    SortOrder.RECENT: ("c.created_at", ""),
    SortOrder.UPDATED: ("c.updated_at", ""),
    SortOrder.TITLE: ("c.title COLLATE NOCASE", ""),
    SortOrder.INSTRUCTOR_AZ: ("c.instructor COLLATE NOCASE", "TRIM(c.instructor) = ''"),
    SortOrder.PRICE_DESC: ("c.price_amount", "c.price_amount IS NULL"),
    SortOrder.PRICE_ASC: ("c.price_amount", "c.price_amount IS NULL"),
    SortOrder.PURCHASED: ("c.purchase_date", "c.purchase_date = ''"),
    SortOrder.RATING: ("c.rating", "c.rating = 0"),
    SortOrder.SIZE: ("c.folder_size_bytes", "c.folder_size_bytes IS NULL"),
}


def _shuffle_key(seed: int, course_id: int) -> bytes:
    """隨機排序用：同一個種子永遠得到同樣的順序，篩選後才不會每次都跳動。"""
    return blake2b(f"{seed}:{course_id}".encode(), digest_size=8).digest()


def _order_terms(order: SortOrder, descending: bool | None) -> tuple[list[str], bool]:
    """組出 ORDER BY 的各個項目；第二個值表示需要隨機種子。"""
    if order == SortOrder.RANDOM:
        return ["shuffle_key(?, c.id)"], True
    if order == SortOrder.MANUAL:
        # 還沒排過的（新加入的）課程在最前面
        return ["c.manual_order ASC", "c.created_at DESC", "c.id DESC"], False
    expr, missing = _SORT_SQL[order]
    desc = order in DESCENDING_SORTS if descending is None else descending
    direction = "DESC" if desc else "ASC"
    terms = [f"CASE WHEN {missing} THEN 1 ELSE 0 END ASC"] if missing else []
    terms.append(f"{expr} {direction}")
    if order == SortOrder.INSTRUCTOR_AZ:
        terms.append("c.title COLLATE NOCASE ASC")
    # 同分時新加入的在前；依加入時間由舊到新時才反過來
    terms.append("c.id ASC" if order == SortOrder.RECENT and not desc else "c.id DESC")
    return terms, False


def _sql_in(values: Iterable[str]) -> str:
    """把固定的狀態值組成 SQL IN 清單（僅用於程式內的常數，非使用者輸入）。"""
    return "(" + ", ".join(f"'{v}'" for v in sorted(values)) + ")"


_OWNED_SQL = f"c.ownership != '{Ownership.WISHLIST.value}'"
_EXPIRING_SQL = (
    f"({_OWNED_SQL} AND c.source_expires_on != '' AND c.source_expires_on <= ? "
    f"AND c.download_status IN {_sql_in(NOT_YET_DOWNLOADED_STATUSES)})"
)
_PENDING_WORK_SQL = f"({_OWNED_SQL} AND c.download_status IN {_sql_in(PENDING_WORK_STATUSES)})"
_NEEDS_REFILL_SQL = f"({_OWNED_SQL} AND c.integrity_status IN {_sql_in(NEEDS_REFILL_STATUSES)})"
_CLOUD_SQL = (
    f"(c.download_status IN {_sql_in(CLOUD_ARCHIVED_STATUSES)} OR TRIM(c.archive_url) != '')"
)


def _expiry_cutoff(today: date | None) -> str:
    return ((today or date.today()) + timedelta(days=EXPIRY_WARN_DAYS)).isoformat()


def _escape_like(keyword: str) -> str:
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

CURRENT_SCHEMA_VERSION: int = MIGRATIONS[-1][0]


class CourseDatabase:
    """封裝 SQLite 連線、遷移與所有課程／標籤 CRUD 操作。"""

    def __init__(
        self,
        db_path: Path | str,
        migrations: list[tuple[int, str, MigrationFunc]] | None = None,
        *,
        pre_migration_backup_dir: Path | str | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._migrations = migrations if migrations is not None else MIGRATIONS
        self._closed = False
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._configure_connection()
        self._conn.create_function("shuffle_key", 2, _shuffle_key, deterministic=True)
        self.pre_migration_backup_path: Path | None = None
        if pre_migration_backup_dir is not None:
            self.pre_migration_backup_path = self._backup_before_migration(Path(pre_migration_backup_dir))
        self.apply_migrations()
        self._has_snapshot_fts = self._table_exists("folder_snapshot_fts")
        self._has_outline_fts = self._table_exists("course_web_snapshot_fts")

    def _table_exists(self, name: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = ? AND type IN ('table', 'view')", (name,)
        ).fetchone()
        return row is not None

    def _backup_before_migration(self, backup_dir: Path) -> Path | None:
        """舊資料庫要升級結構前，先用 SQLite 線上備份 API 複製一份原檔（含 WAL 中的資料）。"""
        if str(self.db_path) == ":memory:":
            return None
        current = self.get_schema_version()
        latest = max((v for v, _, _ in self._migrations), default=0)
        if current <= 0 or current >= latest:
            return None
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = backup_dir / f"pre-migration-schema{current}-to-{latest}-{stamp}.sqlite"
        counter = 1
        while dest.exists():
            dest = backup_dir / f"pre-migration-schema{current}-to-{latest}-{stamp}-{counter}.sqlite"
            counter += 1
        target = sqlite3.connect(str(dest))
        try:
            self._conn.backup(target)
        finally:
            target.close()
        old_backups = sorted(
            backup_dir.glob(PRE_MIGRATION_BACKUP_GLOB), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for old in old_backups[PRE_MIGRATION_BACKUP_KEEP:]:
            try:
                old.unlink()
            except OSError:
                pass
        return dest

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
        """依序套用尚未執行的資料庫遷移，並更新 PRAGMA user_version 與遷移紀錄表。

        每個遷移各自包在一個交易中（SQLite 的 DDL 也可回復），中途失敗會整段還原，
        user_version 停在上一個成功的版本，下次開啟時再重試。
        """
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
            if version <= current_ver:
                continue
            if not self._conn.in_transaction:
                self._conn.execute("BEGIN")
            try:
                func(self._conn)
                self._conn.execute(
                    "INSERT OR REPLACE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                    (version, description, utc_now_iso()),
                )
                self._conn.execute(f"PRAGMA user_version = {int(version)};")
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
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

    @staticmethod
    def _prepare_fields(data: CourseInput, existing: Course | None) -> dict[str, object]:
        """整理要寫入 courses 的欄位；v1.4 欄位為 None 時沿用 existing（或預設值）。"""
        title = data.title.strip()
        if not title:
            raise ValueError(S.err_title_required)

        def keep(value: str | None, current: str, normalize=lambda v: v.strip()) -> str:
            return normalize(value) if value is not None else current

        base = existing or Course(
            id=0, title="", instructor="", url="", tags=[], notes="", image_filename="",
            created_at="", updated_at="",
        )
        url = data.url.strip()
        cloud_url = data.cloud_url.strip()
        fields: dict[str, object] = {
            "title": title,
            "instructor": data.instructor.strip(),
            "url": url,
            "normalized_url": normalize_url_for_compare(url),
            "notes": data.notes.strip(),
            "image_filename": data.image_filename.strip(),
            "price_amount": (
                max(0.0, round(float(data.price_amount), 2)) if data.price_amount is not None else None
            ),
            "price_currency": normalize_currency(data.price_currency),
            "cloud_url": cloud_url,
            "normalized_cloud_url": normalize_cloud_url_for_compare(cloud_url),
            "cloud_passcode": data.cloud_passcode.strip(),
            "archive_password": data.archive_password.strip(),
            "download_status": normalize_download_status(data.download_status),
            "local_folder": data.local_folder.strip(),
            "watch_status": normalize_watch_status(data.watch_status),
            "subtitle_type": normalize_subtitle_type(data.subtitle_type),
            "has_assets": 1 if data.has_assets else 0,
            "archive_url": keep(data.archive_url, base.archive_url),
            "source_expires_on": keep(data.source_expires_on, base.source_expires_on, normalize_iso_date),
            "ownership": keep(data.ownership, base.ownership, normalize_ownership),
            "purchase_channel": keep(data.purchase_channel, base.purchase_channel),
            "purchase_date": keep(data.purchase_date, base.purchase_date, normalize_iso_date),
            "integrity_status": keep(
                data.integrity_status, base.integrity_status, normalize_integrity_status
            ),
            "archive_media_label": keep(data.archive_media_label, base.archive_media_label),
            "local_volume_serial": keep(
                data.local_volume_serial, base.local_volume_serial, lambda v: v.strip().upper()
            ),
            "local_volume_label": keep(data.local_volume_label, base.local_volume_label),
            "local_relative_path": keep(data.local_relative_path, base.local_relative_path),
            "rating": normalize_rating(data.rating) if data.rating is not None else base.rating,
        }
        return fields

    def add_course(
        self,
        data: CourseInput,
        *,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> Course:
        fields = self._prepare_fields(data, None)
        tags = normalize_tag_list(data.tags)
        now = utc_now_iso()
        fields["created_at"] = created_at or now
        fields["updated_at"] = updated_at or fields["created_at"]

        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        with self._conn:
            cur = self._conn.execute(
                f"INSERT INTO courses ({columns}) VALUES ({placeholders})",
                tuple(fields.values()),
            )
            course_id = int(cur.lastrowid)
            self._set_course_tags(course_id, tags)
            if data.resources:
                self._set_course_resources(course_id, data.resources)
            if data.snapshot is not None:
                self._set_course_snapshot(course_id, data.snapshot)

        course = self.get_course(course_id)
        assert course is not None
        return course

    def update_course(self, course_id: int, data: CourseInput) -> Course:
        if not data.title.strip():
            raise ValueError(S.err_title_required)
        existing = self.get_course(course_id)
        if existing is None:
            raise KeyError(S.err_course_not_found.format(course_id=course_id))

        fields = self._prepare_fields(data, existing)
        tags = normalize_tag_list(data.tags)
        # 換了本機資料夾時，舊的掃描結果與目錄樹快照已不適用
        folder_changed = fields["local_folder"] != existing.local_folder
        if folder_changed:
            # 換了資料夾：舊的硬碟序號／相對路徑已不適用（除非這次一併提供）
            for key, value in (
                ("local_volume_serial", data.local_volume_serial),
                ("local_volume_label", data.local_volume_label),
                ("local_relative_path", data.local_relative_path),
            ):
                if value is None:
                    fields[key] = ""
        fields["updated_at"] = utc_now_iso()

        assignments = ", ".join(f"{name} = ?" for name in fields)
        with self._conn:
            self._conn.execute(
                f"UPDATE courses SET {assignments} WHERE id = ?",
                (*fields.values(), course_id),
            )
            self._set_course_tags(course_id, tags)
            if data.resources is not None:
                self._set_course_resources(course_id, data.resources)
            if data.snapshot is not None:
                self._set_course_snapshot(course_id, data.snapshot)
            if folder_changed:
                self._clear_folder_scan(course_id)
            self._prune_unused_tags()

        updated = self.get_course(course_id)
        assert updated is not None
        return updated

    def batch_update(
        self,
        course_ids: Iterable[int],
        *,
        download_status: str | None = None,
        ownership: str | None = None,
        integrity_status: str | None = None,
        rating: int | None = None,
        add_tags: list[str] | None = None,
    ) -> int:
        """批次修改多門課程的狀態或加上標籤，回傳實際影響的課程數。"""
        ids = sorted({int(i) for i in course_ids})
        if not ids:
            return 0
        assignments: list[str] = []
        params: list[object] = []
        if download_status is not None:
            assignments.append("download_status = ?")
            params.append(normalize_download_status(download_status))
        if ownership is not None:
            assignments.append("ownership = ?")
            params.append(normalize_ownership(ownership))
        if integrity_status is not None:
            assignments.append("integrity_status = ?")
            params.append(normalize_integrity_status(integrity_status))
        if rating is not None:
            assignments.append("rating = ?")
            params.append(normalize_rating(rating))
        tags = normalize_tag_list(add_tags or [])
        if not assignments and not tags:
            return 0

        now = utc_now_iso()
        affected = 0
        with self._conn:
            for start in range(0, len(ids), 500):
                chunk = ids[start : start + 500]
                marks = ", ".join("?" for _ in chunk)
                cur = self._conn.execute(
                    f"UPDATE courses SET {', '.join(assignments + ['updated_at = ?'])} "
                    f"WHERE id IN ({marks})",
                    (*params, now, *chunk),
                )
                affected += cur.rowcount
            if tags:
                existing_tags = self._fetch_tags_for_courses(ids)
                for course_id in ids:
                    current = existing_tags.get(course_id, [])
                    self._set_course_tags(course_id, normalize_tag_list(current + tags))
        return affected

    def mark_purchased(
        self,
        course_id: int,
        *,
        price_amount: float | None = None,
        price_currency: str | None = None,
        purchase_date: str | None = None,
        purchase_channel: str | None = None,
        cloud_url: str | None = None,
        cloud_passcode: str | None = None,
        archive_password: str | None = None,
    ) -> Course | None:
        """願望清單「轉為已購買」：改為已購買，並寫入有給的欄位（None 代表保留原值）。"""
        if self.get_course(course_id) is None:
            return None
        assignments = ["ownership = ?", "updated_at = ?"]
        params: list[object] = [Ownership.OWNED.value, utc_now_iso()]

        def put(column: str, value: object) -> None:
            assignments.append(f"{column} = ?")
            params.append(value)

        if price_amount is not None:
            put("price_amount", max(0.0, round(float(price_amount), 2)))
        if price_currency is not None:
            put("price_currency", normalize_currency(price_currency))
        if purchase_date is not None:
            put("purchase_date", normalize_iso_date(purchase_date))
        if purchase_channel is not None:
            put("purchase_channel", purchase_channel.strip())
        if cloud_url is not None:
            put("cloud_url", cloud_url.strip())
            put("normalized_cloud_url", normalize_cloud_url_for_compare(cloud_url))
        if cloud_passcode is not None:
            put("cloud_passcode", cloud_passcode.strip())
        if archive_password is not None:
            put("archive_password", archive_password.strip())
        with self._conn:
            self._conn.execute(
                f"UPDATE courses SET {', '.join(assignments)} WHERE id = ?", (*params, course_id)
            )
        return self.get_course(course_id)

    def save_folder_scan(self, course_id: int, result: FolderScanResult) -> None:
        """寫入本機資料夾掃描結果與目錄樹快照。"""
        scanned_at = result.scanned_at or utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                UPDATE courses
                SET folder_size_bytes = ?, folder_video_count = ?, folder_has_archives = ?,
                    folder_scanned_at = ?
                WHERE id = ?
                """,
                (
                    int(result.total_bytes),
                    int(result.video_count),
                    1 if result.archive_count > 0 else 0,
                    scanned_at,
                    course_id,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO course_folder_snapshots (course_id, tree_text, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(course_id) DO UPDATE SET
                    tree_text = excluded.tree_text,
                    updated_at = excluded.updated_at
                """,
                (course_id, result.tree_text, scanned_at),
            )

    def set_folder_location(
        self,
        course_id: int,
        local_folder: str,
        *,
        volume_serial: str | None = None,
        volume_label: str | None = None,
        relative_path: str | None = None,
    ) -> None:
        """更新本機資料夾位置但保留掃描結果（磁碟代號變了、資料夾改名時用）。None 代表不變。"""
        sets = ["local_folder = ?", "updated_at = ?"]
        params: list = [local_folder.strip(), utc_now_iso()]
        for column, value in (
            ("local_volume_serial", volume_serial),
            ("local_volume_label", volume_label),
            ("local_relative_path", relative_path),
        ):
            if value is not None:
                sets.append(f"{column} = ?")
                params.append(value.strip().upper() if column == "local_volume_serial" else value.strip())
        params.append(course_id)
        with self._conn:
            self._conn.execute(f"UPDATE courses SET {', '.join(sets)} WHERE id = ?", params)

    def mark_cloud_uploaded(
        self,
        course_id: int,
        *,
        archive_url: str | None = None,
        update_status: bool = True,
    ) -> Course | None:
        """上傳個人雲端完成：狀態改成「已上傳個人雲端」（原本已歸檔硬碟則為雙備份），可同時回填個人歸檔路徑。

        archive_url 為 None 代表不變。回傳更新後的課程；課程不存在回傳 None。
        """
        row = self._conn.execute("SELECT download_status FROM courses WHERE id = ?", (course_id,)).fetchone()
        if row is None:
            return None
        sets = ["updated_at = ?"]
        params: list = [utc_now_iso()]
        if update_status:
            sets.append("download_status = ?")
            params.append(status_after_cloud_upload(str(row["download_status"] or "")))
        if archive_url is not None:
            sets.append("archive_url = ?")
            params.append(archive_url.strip())
        params.append(course_id)
        with self._conn:
            self._conn.execute(f"UPDATE courses SET {', '.join(sets)} WHERE id = ?", params)
        return self.get_course(course_id)

    def record_drive_copy(self, course_id: int, url: str, label: str) -> None:
        """記下課程資料夾在 Google 雲端硬碟的網址，並更新下載狀態。

        「個人雲端歸檔連結」已經有別的網址時不覆蓋，改放進額外資源；同一個網址不重複加。
        """
        course = self.get_course(course_id)
        if course is None:
            return
        known = {course.archive_url.strip(), *(r.url.strip() for r in course.resources)}
        vacant = not course.archive_url.strip().startswith(("https://", "http://"))
        self.mark_cloud_uploaded(course_id, archive_url=url if vacant and url not in known else None)
        if not vacant and url not in known:
            with self._conn:
                self._set_course_resources(course_id, [*course.resources, CourseResource(label=label, url=url)])

    def courses_by_drive_folder(self) -> dict[str, set[int]]:
        """{Google 雲端硬碟資料夾編號: 連結指向它的課程}，不含回收桶。"""
        rows = self._conn.execute(
            """
            SELECT id, archive_url AS url FROM courses
            WHERE deleted_at = '' AND archive_url LIKE 'https://drive.google.com/%'
            UNION ALL
            SELECT r.course_id, r.url FROM course_resources r JOIN courses c ON c.id = r.course_id
            WHERE c.deleted_at = '' AND r.url LIKE 'https://drive.google.com/%'
            """
        )
        found: dict[str, set[int]] = {}
        for row in rows:
            folder_id = folder_id_of(row["url"])
            if folder_id:
                found.setdefault(folder_id, set()).add(int(row["id"]))
        return found

    def get_folder_snapshot(self, course_id: int) -> str:
        row = self._conn.execute(
            "SELECT tree_text FROM course_folder_snapshots WHERE course_id = ?", (course_id,)
        ).fetchone()
        return str(row["tree_text"]) if row else ""

    def get_course_snapshot(self, course_id: int) -> CourseSnapshot:
        """課程介紹與大綱快照；沒有快照時回傳空白內容。"""
        row = self._conn.execute(
            "SELECT description, syllabus, source_url, captured_at FROM course_web_snapshots WHERE course_id = ?",
            (course_id,),
        ).fetchone()
        return CourseSnapshot(*(str(v) for v in row)) if row else CourseSnapshot()

    def _set_course_snapshot(self, course_id: int, snapshot: CourseSnapshot) -> None:
        if snapshot.is_empty:
            self._conn.execute("DELETE FROM course_web_snapshots WHERE course_id = ?", (course_id,))
            return
        self._conn.execute(
            """
            INSERT INTO course_web_snapshots (course_id, description, syllabus, source_url, captured_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(course_id) DO UPDATE SET
                description = excluded.description,
                syllabus = excluded.syllabus,
                source_url = excluded.source_url,
                captured_at = excluded.captured_at
            """,
            (
                course_id,
                snapshot.description.strip(),
                snapshot.syllabus.strip(),
                snapshot.source_url.strip(),
                snapshot.captured_at.strip() or utc_now_iso(),
            ),
        )

    def ignore_duplicates(self, course_ids: Iterable[int]) -> None:
        """把這幾門課兩兩標記為「確認非重複」，之後健檢不再列出。"""
        now = utc_now_iso()
        pairs = [(a, b, now) for a, b in combinations(sorted(set(course_ids)), 2)]
        with self._conn:
            self._conn.executemany(
                "INSERT OR IGNORE INTO duplicate_ignores (course_id_a, course_id_b, created_at) VALUES (?, ?, ?)",
                pairs,
            )

    def list_ignored_duplicates(self) -> set[tuple[int, int]]:
        """已確認非重複的課程配對，編號小的在前。"""
        rows = self._conn.execute("SELECT course_id_a, course_id_b FROM duplicate_ignores").fetchall()
        return {(int(r[0]), int(r[1])) for r in rows}

    def clear_ignored_duplicates(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM duplicate_ignores")

    def _clear_folder_scan(self, course_id: int) -> None:
        self._conn.execute(
            """
            UPDATE courses
            SET folder_size_bytes = NULL, folder_video_count = NULL, folder_has_archives = 0,
                folder_scanned_at = ''
            WHERE id = ?
            """,
            (course_id,),
        )
        self._conn.execute("DELETE FROM course_folder_snapshots WHERE course_id = ?", (course_id,))

    # ------------------------------------------------------------------
    # 回收桶、手動排序、課程資料夾與封面主色
    # ------------------------------------------------------------------

    def _set_deleted(self, course_ids: Iterable[int], value: str, condition: str) -> int:
        affected = 0
        with self._conn:
            for course_id in set(course_ids):
                affected += self._conn.execute(
                    f"UPDATE courses SET deleted_at = ? WHERE id = ? AND {condition}", (value, course_id)
                ).rowcount
        return affected

    def trash_courses(self, course_ids: Iterable[int]) -> int:
        """移到回收桶；資料與封面都保留，還原後完全一樣。"""
        return self._set_deleted(course_ids, utc_now_iso(), "deleted_at = ''")

    def restore_courses(self, course_ids: Iterable[int]) -> int:
        return self._set_deleted(course_ids, "", "deleted_at != ''")

    def move_in_manual_order(
        self, course_ids: Iterable[int], before_id: int | None = None, after_id: int | None = None
    ) -> None:
        """手動排序：把課程移到 before_id 前面或 after_id 後面，都沒指定就移到最後。"""
        moving = list(dict.fromkeys(course_ids))
        terms, _ = _order_terms(SortOrder.MANUAL, None)
        # 回收桶裡的課程也一起編號，還原後才會回到原本的位置
        current = [int(r[0]) for r in self._conn.execute(f"SELECT c.id FROM courses c ORDER BY {', '.join(terms)}")]
        moving = [i for i in moving if i in set(current)]
        rest = [i for i in current if i not in set(moving)]
        at = len(rest)
        if before_id in rest:
            at = rest.index(before_id)
        elif after_id in rest:
            at = rest.index(after_id) + 1
        ordered = rest[:at] + moving + rest[at:]
        with self._conn:
            self._conn.executemany(
                "UPDATE courses SET manual_order = ? WHERE id = ?", [(n, i) for n, i in enumerate(ordered, start=1)]
            )

    def set_manual_order(self, course_id: int, position: int) -> None:
        """匯入備份時還原手動排序的位置。"""
        with self._conn:
            self._conn.execute("UPDATE courses SET manual_order = ? WHERE id = ?", (int(position), course_id))

    def list_folders(self) -> list[Folder]:
        rows = self._conn.execute(
            """
            SELECT f.id, f.name, COUNT(c.id)
            FROM folders f
            LEFT JOIN course_folders cf ON cf.folder_id = f.id
            LEFT JOIN courses c ON c.id = cf.course_id AND c.deleted_at = ''
            GROUP BY f.id
            ORDER BY f.sort_order, f.id
            """
        ).fetchall()
        return [Folder(int(r[0]), str(r[1]), int(r[2])) for r in rows]

    def count_unfiled(self) -> int:
        """還沒放進任何資料夾的課程數。"""
        return int(self._conn.execute(
            "SELECT COUNT(*) FROM courses WHERE deleted_at = '' AND id NOT IN (SELECT course_id FROM course_folders)"
        ).fetchone()[0])

    def _check_folder_name(self, name: str, own_id: int | None = None) -> str:
        cleaned = " ".join(name.split())
        if not cleaned:
            raise ValueError(S.err_folder_name_empty)
        if any(f.name.casefold() == cleaned.casefold() and f.id != own_id for f in self.list_folders()):
            raise ValueError(S.err_folder_exists.format(name=cleaned))
        return cleaned

    def add_folder(self, name: str) -> Folder:
        cleaned = self._check_folder_name(name)
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO folders (name, sort_order) SELECT ?, COALESCE(MAX(sort_order), 0) + 1 FROM folders",
                (cleaned,),
            )
        return Folder(int(cur.lastrowid), cleaned)

    def rename_folder(self, folder_id: int, name: str) -> None:
        cleaned = self._check_folder_name(name, folder_id)
        with self._conn:
            self._conn.execute("UPDATE folders SET name = ? WHERE id = ?", (cleaned, folder_id))

    def delete_folder(self, folder_id: int) -> None:
        """刪除資料夾本身；裡面的課程都會保留。"""
        with self._conn:
            self._conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))

    def move_folder(self, folder_id: int, offset: int) -> None:
        """在左側清單裡往上（-1）或往下（1）移一格。"""
        ids = [f.id for f in self.list_folders()]
        if folder_id not in ids:
            return
        at = ids.index(folder_id)
        ids.insert(max(0, min(len(ids) - 1, at + offset)), ids.pop(at))
        with self._conn:
            self._conn.executemany("UPDATE folders SET sort_order = ? WHERE id = ?", [(n, i) for n, i in enumerate(ids)])

    def add_to_folder(self, folder_id: int, course_ids: Iterable[int]) -> int:
        """放進資料夾，回傳新放進去的課程數；一門課可以同時在好幾個資料夾。"""
        added = 0
        with self._conn:
            for course_id in set(course_ids):
                added += self._conn.execute(
                    "INSERT OR IGNORE INTO course_folders (folder_id, course_id) VALUES (?, ?)", (folder_id, course_id)
                ).rowcount
        return added

    def remove_from_folder(self, folder_id: int, course_ids: Iterable[int]) -> int:
        removed = 0
        with self._conn:
            for course_id in set(course_ids):
                removed += self._conn.execute(
                    "DELETE FROM course_folders WHERE folder_id = ? AND course_id = ?", (folder_id, course_id)
                ).rowcount
        return removed

    def folder_membership(self) -> dict[int, list[int]]:
        """每門課所在的資料夾編號，依左側清單的順序。"""
        result: dict[int, list[int]] = {}
        for row in self._conn.execute(
            """
            SELECT cf.course_id, cf.folder_id FROM course_folders cf
            JOIN folders f ON f.id = cf.folder_id ORDER BY f.sort_order, f.id
            """
        ):
            result.setdefault(int(row[0]), []).append(int(row[1]))
        return result

    def missing_cover_colors(self) -> list[str]:
        """還沒分析過主色的封面檔名。"""
        rows = self._conn.execute(
            """
            SELECT DISTINCT image_filename FROM courses
            WHERE image_filename != '' AND image_filename NOT IN (SELECT image_filename FROM cover_colors)
            """
        ).fetchall()
        return [str(r[0]) for r in rows]

    def save_cover_colors(self, palettes: dict[str, str]) -> None:
        with self._conn:
            self._conn.executemany(
                "INSERT OR REPLACE INTO cover_colors (image_filename, palette) VALUES (?, ?)", list(palettes.items())
            )

    def cover_palettes(self) -> dict[str, str]:
        """每張封面分析出來的顏色，格式見 `cover_colors.parse_palette`。"""
        rows = self._conn.execute("SELECT image_filename, palette FROM cover_colors WHERE palette != ''").fetchall()
        return {str(name): str(text) for name, text in rows}

    def quick_stats(self) -> QuickStats:
        row = self._conn.execute(
            """
            SELECT COUNT(*), COALESCE(SUM(ownership != ?), 0), COALESCE(SUM(watch_status = ?), 0),
                   AVG(NULLIF(rating, 0)), COALESCE(SUM(folder_size_bytes), 0)
            FROM courses WHERE deleted_at = ''
            """,
            (Ownership.WISHLIST.value, WatchStatus.COMPLETED.value),
        ).fetchone()
        spending = self._conn.execute(
            """
            SELECT price_currency, SUM(price_amount) FROM courses
            WHERE deleted_at = '' AND ownership != ? GROUP BY price_currency
            HAVING SUM(price_amount) > 0 ORDER BY COUNT(*) DESC, price_currency
            """,
            (Ownership.WISHLIST.value,),
        ).fetchall()
        return QuickStats(
            total=int(row[0]), owned=int(row[1]), finished=int(row[2]), average_rating=row[3], file_bytes=int(row[4]),
            spending=tuple((str(currency), float(amount)) for currency, amount in spending),
        )

    def _covers_matching(self, colors: Iterable[str]) -> list[str]:
        wanted = list(colors)
        rows = self._conn.execute("SELECT image_filename, palette FROM cover_colors WHERE palette != ''").fetchall()
        return [
            str(name) for name, text in rows if any(palette_matches(parse_palette(str(text)), c) for c in wanted)
        ]

    def delete_course(self, course_id: int) -> Course | None:
        """永久刪除，無法復原。介面上一律先移到回收桶（trash_courses）。"""
        existing = self.get_course(course_id)
        if existing is None:
            return None
        with self._conn:
            self._conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
            self._conn.execute(
                "DELETE FROM cover_colors WHERE image_filename = ? AND NOT EXISTS "
                "(SELECT 1 FROM courses WHERE courses.image_filename = cover_colors.image_filename)",
                (existing.image_filename,),
            )
            self._prune_unused_tags()
        return existing

    def is_image_used(self, image_filename: str) -> bool:
        """還有沒有課程使用這張封面。"""
        row = self._conn.execute(
            "SELECT 1 FROM courses WHERE image_filename = ? COLLATE NOCASE LIMIT 1", (image_filename.strip(),)
        ).fetchone()
        return row is not None

    def clear_all_courses(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM course_tags;")
            self._conn.execute("DELETE FROM course_resources;")
            self._conn.execute("DELETE FROM course_folder_snapshots;")
            self._conn.execute("DELETE FROM courses;")
            self._conn.execute("DELETE FROM folders;")
            self._conn.execute("DELETE FROM cover_colors;")
            self._conn.execute("DELETE FROM tags;")

    def get_course(self, course_id: int) -> Course | None:
        row = self._conn.execute(
            "SELECT * FROM courses WHERE id = ?",
            (course_id,),
        ).fetchone()
        if row is None:
            return None
        return self._rows_to_courses([row])[0]

    def count_courses(self, *, include_trashed: bool = False) -> int:
        where = "" if include_trashed else " WHERE deleted_at = ''"
        row = self._conn.execute(f"SELECT COUNT(*) FROM courses{where}").fetchone()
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
                "SELECT * FROM courses WHERE normalized_url = ? AND id != ? AND deleted_at = '' ORDER BY id ASC",
                (normalized, exclude_course_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM courses WHERE normalized_url = ? AND deleted_at = '' ORDER BY id ASC",
                (normalized,),
            ).fetchall()

        return self._rows_to_courses(rows)

    def find_duplicates_by_cloud_url(
        self,
        cloud_url: str,
        *,
        exclude_course_id: int | None = None,
    ) -> list[Course]:
        """依標準化雲端下載連結（百度網盤／Google 雲端等）尋找重複課程。

        會同時比對主要來源連結、課程網址與所有額外資源連結。
        """
        normalized = normalize_cloud_url_for_compare(cloud_url)
        if not normalized:
            return []

        rows = self._conn.execute(
            """
            SELECT * FROM courses
            WHERE (
                normalized_cloud_url = ?
                OR normalized_url = ?
                OR id IN (SELECT course_id FROM course_resources WHERE normalized_url = ?)
            ) AND id != ? AND deleted_at = ''
            ORDER BY id ASC
            """,
            (normalized, normalized, normalized, -1 if exclude_course_id is None else exclude_course_id),
        ).fetchall()
        return self._rows_to_courses(rows)

    def list_courses(
        self,
        *,
        search: str = "",
        selected_tags: list[str] | None = None,
        tag_match_all: bool = False,
        sort_order: SortOrder = SortOrder.RECENT,
        descending: bool | None = None,
        random_seed: int = 0,
        download_status: str | None = None,
        watch_status: str | None = None,
        subtitle_filter: str | None = None,
        has_assets_only: bool = False,
        quick_view: str | None = None,
        media_label: str | None = None,
        integrity_status: str | None = None,
        purchase_channel: str | None = None,
        ratings: Iterable[int] | None = None,
        cover_colors: Iterable[str] | None = None,
        added: str | None = None,
        size: str | None = None,
        folder_id: int | None = None,
        only_ids: Iterable[int] | None = None,
        include_trashed: bool = False,
        search_snapshots: bool = True,
        search_outlines: bool = True,
        pin_expiring: bool = False,
        today: date | None = None,
    ) -> list[Course]:
        """依搜尋關鍵字、多選標籤、快速檢視、歸檔位置、各項狀態與排序方式查詢課程清單。

        - 預設多選標籤採聯集，tag_match_all=True 改為交集。
        - quick_view：all／board（願望清單以外）／wishlist／expiring／pending_work／needs_refill／cloud／trash。回收桶裡的課程只在 trash 出現，或指定 include_trashed。
        - media_label：只顯示歸檔在指定硬碟標籤的課程。
        - purchase_channel：只顯示指定購買管道；空字串代表「未填購買管道」，None 代表不篩選。
        - search_snapshots：搜尋時一併比對離線目錄樹快照（外接硬碟沒接上也搜得到）。
        - search_outlines：搜尋時一併比對課程介紹與大綱快照。
        - descending：None 代表該排序的預設方向；沒有資料的課程一律排最後。
        - ratings：只顯示這些評分（0 = 未評分）；cover_colors：封面含有其中任一種顏色。
        - added：加入時間（ADDED_*）；size：本機資料夾大小（SIZE_*）。
        - folder_id：只顯示這個課程資料夾，FOLDER_NONE 代表還沒放進任何資料夾。
        - only_ids：只在這些課程裡找（例如某個雲端資料夾裡的課程）。
        - pin_expiring：把來源連結快到期／已過期且尚未下載完成的課程排在最前面。
        """
        where_clauses: list[str] = []
        params: list[object] = []
        cutoff = _expiry_cutoff(today)

        keyword = search.strip()
        if keyword:
            # 有繁簡寫法的字改用 GLOB，一次比對各種寫法；其他維持 LIKE，長文字才用得到全文索引
            use_glob = has_variants(keyword)
            # 跳脫萬用字元，讓搜尋「100%」或「a_b」時是字面比對
            pattern = glob_pattern(keyword) if use_glob else f"%{_escape_like(keyword)}%"
            match = "GLOB ?" if use_glob else "LIKE ? ESCAPE '\\'"
            text_columns = (
                "c.title", "c.instructor", "c.notes", "c.url", "c.cloud_url", "c.local_folder",
                "c.archive_url", "c.purchase_channel", "c.archive_media_label",
            )
            parts = [f"{col} {match}" for col in text_columns]
            params.extend([pattern] * len(text_columns))
            parts.append(
                f"""EXISTS (
                    SELECT 1
                    FROM course_tags ct_s
                    JOIN tags t_s ON t_s.id = ct_s.tag_id
                    WHERE ct_s.course_id = c.id AND t_s.name {match}
                )"""
            )
            parts.append(
                f"""EXISTS (
                    SELECT 1 FROM course_resources r_s
                    WHERE r_s.course_id = c.id
                      AND (r_s.label {match} OR r_s.url {match})
                )"""
            )
            params.extend([pattern] * 3)
            if search_snapshots:
                source = (
                    "SELECT rowid FROM folder_snapshot_fts"
                    if self._has_snapshot_fts and not use_glob
                    else "SELECT course_id FROM course_folder_snapshots"
                )
                parts.append(f"c.id IN ({source} WHERE tree_text {match})")
                params.append(pattern)
            if search_outlines:
                source = (
                    "SELECT rowid FROM course_web_snapshot_fts"
                    if self._has_outline_fts and not use_glob
                    else "SELECT course_id FROM course_web_snapshots"
                )
                parts.append(f"c.id IN ({source} WHERE description {match} OR syllabus {match})")
                params.extend([pattern] * 2)
            where_clauses.append("(" + " OR ".join(parts) + ")")

        view = (quick_view or QUICK_VIEW_ALL).strip()
        if view == QUICK_VIEW_WISHLIST:
            where_clauses.append(f"c.ownership = '{Ownership.WISHLIST.value}'")
        elif view == QUICK_VIEW_BOARD:
            where_clauses.append(f"c.ownership != '{Ownership.WISHLIST.value}'")
        elif view == QUICK_VIEW_EXPIRING:
            where_clauses.append(_EXPIRING_SQL)
            params.append(cutoff)
        elif view == QUICK_VIEW_PENDING_WORK:
            where_clauses.append(_PENDING_WORK_SQL)
        elif view == QUICK_VIEW_NEEDS_REFILL:
            where_clauses.append(_NEEDS_REFILL_SQL)
        elif view == QUICK_VIEW_CLOUD:
            where_clauses.append(_CLOUD_SQL)
        if view == QUICK_VIEW_TRASH:
            where_clauses.append("c.deleted_at != ''")
        elif not include_trashed:
            where_clauses.append("c.deleted_at = ''")

        rating_values = sorted({normalize_rating(r) for r in ratings or ()})
        if rating_values:
            where_clauses.append(f"c.rating IN ({', '.join(str(r) for r in rating_values)})")
        color_values = list(cover_colors or ())
        if color_values:
            where_clauses.append("c.image_filename IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(self._covers_matching(color_values)))
        if added:
            where_clauses.append("c.created_at >= ?")
            params.append(_added_since(added, today))
        if size in _SIZE_SQL:
            where_clauses.append(f"({_SIZE_SQL[size]})")
        if folder_id == FOLDER_NONE:
            where_clauses.append("c.id NOT IN (SELECT course_id FROM course_folders)")
        elif folder_id is not None:
            where_clauses.append("c.id IN (SELECT course_id FROM course_folders WHERE folder_id = ?)")
            params.append(folder_id)
        if only_ids is not None:
            where_clauses.append("c.id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(list(only_ids)))

        if media_label is not None and media_label.strip():
            where_clauses.append("c.archive_media_label = ? COLLATE NOCASE")
            params.append(media_label.strip())

        if integrity_status and integrity_status != "all":
            where_clauses.append("c.integrity_status = ?")
            params.append(normalize_integrity_status(integrity_status))

        if purchase_channel is not None:
            where_clauses.append("TRIM(c.purchase_channel) = ? COLLATE NOCASE")
            params.append(purchase_channel.strip())

        if download_status and download_status != "all":
            where_clauses.append("c.download_status = ?")
            params.append(normalize_download_status(download_status))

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

        order_terms, needs_seed = _order_terms(sort_order, descending)
        if pin_expiring or view == QUICK_VIEW_EXPIRING:
            # 快到期／已過期的排最前面，越急越前面
            order_terms[:0] = [
                f"CASE WHEN {_EXPIRING_SQL} THEN 0 ELSE 1 END ASC",
                f"CASE WHEN {_EXPIRING_SQL} THEN c.source_expires_on END ASC",
            ]
            params.extend([cutoff, cutoff])
        if needs_seed:
            params.append(random_seed)
        order_sql = f"ORDER BY {', '.join(order_terms)}"

        query = f"SELECT c.* FROM courses c {where_sql} {order_sql}"
        rows = self._conn.execute(query, params).fetchall()
        return self._rows_to_courses(rows)

    def count_quick_views(self, *, today: date | None = None) -> QuickViewCounts:
        """左側「快速檢視」各項目的即時課程數（一次查詢算完）。"""
        cutoff = _expiry_cutoff(today)
        row = self._conn.execute(
            f"""
            SELECT
                COUNT(*) AS all_count,
                COALESCE(SUM(CASE WHEN c.ownership = '{Ownership.WISHLIST.value}' THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_EXPIRING_SQL} THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_PENDING_WORK_SQL} THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_NEEDS_REFILL_SQL} THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN {_CLOUD_SQL} THEN 1 ELSE 0 END), 0)
            FROM courses c WHERE c.deleted_at = ''
            """,
            (cutoff,),
        ).fetchone()
        trashed = self.count_courses(include_trashed=True) - int(row[0])
        # 看板不含還沒買的課程
        return QuickViewCounts(*(int(v) for v in row), board=int(row[0]) - int(row[1]), trash=trashed)

    def list_media_label_counts(self) -> list[TagCount]:
        """已使用的歸檔媒體（硬碟）標籤與課程數，依名稱排序。"""
        rows = self._conn.execute(
            """
            SELECT MIN(archive_media_label) AS name, COUNT(*) AS cnt
            FROM courses
            WHERE TRIM(archive_media_label) != '' AND deleted_at = ''
            GROUP BY archive_media_label COLLATE NOCASE
            ORDER BY name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [TagCount(name=str(r["name"]), count=int(r["cnt"])) for r in rows]

    def list_purchase_channels(self) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT purchase_channel FROM courses
            WHERE TRIM(purchase_channel) != '' AND deleted_at = ''
            ORDER BY purchase_channel COLLATE NOCASE ASC
            """
        ).fetchall()
        return [str(r["purchase_channel"]) for r in rows]

    def list_tag_counts(self) -> list[TagCount]:
        """取得所有使用中標籤與其課程數量（依課程數遞減、名稱遞增排序）。"""
        rows = self._conn.execute(
            """
            SELECT t.name AS name, COUNT(ct.course_id) AS cnt
            FROM tags t
            JOIN course_tags ct ON ct.tag_id = t.id
            JOIN courses c ON c.id = ct.course_id AND c.deleted_at = ''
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

    def _set_course_resources(self, course_id: int, resources: list[CourseResource]) -> None:
        self._conn.execute("DELETE FROM course_resources WHERE course_id = ?", (course_id,))
        order = 0
        for res in resources:
            url = (res.url or "").strip()
            label = (res.label or "").strip()
            passcode = (res.passcode or "").strip()
            archive_pwd = (res.archive_password or "").strip()
            if not (url or label or passcode or archive_pwd):
                continue
            self._conn.execute(
                """
                INSERT INTO course_resources
                    (course_id, sort_order, label, url, normalized_url, passcode, archive_password)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    course_id,
                    order,
                    label,
                    url,
                    normalize_cloud_url_for_compare(url),
                    passcode,
                    archive_pwd,
                ),
            )
            order += 1

    def _fetch_resources_for_courses(self, course_ids: list[int]) -> dict[int, list[CourseResource]]:
        result: dict[int, list[CourseResource]] = {cid: [] for cid in course_ids}
        for start in range(0, len(course_ids), 500):
            chunk = course_ids[start : start + 500]
            marks = ", ".join("?" for _ in chunk)
            rows = self._conn.execute(
                f"""
                SELECT id, course_id, label, url, passcode, archive_password
                FROM course_resources
                WHERE course_id IN ({marks})
                ORDER BY course_id, sort_order, id
                """,
                chunk,
            ).fetchall()
            for r in rows:
                result[int(r["course_id"])].append(
                    CourseResource(
                        id=int(r["id"]),
                        label=str(r["label"]),
                        url=str(r["url"]),
                        passcode=str(r["passcode"]),
                        archive_password=str(r["archive_password"]),
                    )
                )
        return result

    def _rows_to_courses(self, rows: list[sqlite3.Row]) -> list[Course]:
        if not rows:
            return []
        ids = [int(r["id"]) for r in rows]
        tags_map = self._fetch_tags_for_courses(ids)
        res_map = self._fetch_resources_for_courses(ids)
        return [
            self._row_to_course(r, tags_map.get(int(r["id"]), []), res_map.get(int(r["id"]), []))
            for r in rows
        ]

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
    def _row_to_course(
        row: sqlite3.Row, tags: list[str], resources: list[CourseResource] | None = None
    ) -> Course:
        keys = set(row.keys())
        raw_price = row["price_amount"] if "price_amount" in keys else None

        def text(name: str, default: str = "") -> str:
            return str(row[name]) if name in keys and row[name] is not None else default

        def opt_int(name: str) -> int | None:
            return int(row[name]) if name in keys and row[name] is not None else None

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
            download_status=normalize_download_status(
                text("download_status", DownloadStatus.NOT_DOWNLOADED.value)
            ),
            local_folder=str(row["local_folder"]) if "local_folder" in keys else "",
            watch_status=(
                str(row["watch_status"])
                if "watch_status" in keys
                else WatchStatus.UNWATCHED.value
            ),
            subtitle_type=str(row["subtitle_type"]) if "subtitle_type" in keys else "",
            has_assets=bool(row["has_assets"]) if "has_assets" in keys else False,
            archive_url=text("archive_url"),
            source_expires_on=text("source_expires_on"),
            ownership=normalize_ownership(text("ownership", Ownership.OWNED.value)),
            purchase_channel=text("purchase_channel"),
            purchase_date=text("purchase_date"),
            integrity_status=normalize_integrity_status(
                text("integrity_status", IntegrityStatus.UNKNOWN.value)
            ),
            archive_media_label=text("archive_media_label"),
            local_volume_serial=text("local_volume_serial"),
            local_volume_label=text("local_volume_label"),
            local_relative_path=text("local_relative_path"),
            folder_size_bytes=opt_int("folder_size_bytes"),
            folder_video_count=opt_int("folder_video_count"),
            folder_has_archives=bool(opt_int("folder_has_archives") or 0),
            folder_scanned_at=text("folder_scanned_at"),
            resources=list(resources or []),
            rating=opt_int("rating") or 0,
            manual_order=opt_int("manual_order") or 0,
            deleted_at=text("deleted_at"),
        )


def summarize_courses(courses: list[Course]) -> dict[str, object]:
    """統計指定課程清單的已下載數、已看完數與各幣別累計花費（願望清單不計入）。"""
    downloaded_count = 0
    completed_count = 0
    spending: dict[str, float] = {}

    for c in courses:
        if c.is_wishlist:
            continue
        if c.download_status in DOWNLOADED_STATUSES:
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
