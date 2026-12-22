"""買前批次撞課檢查：把賣家清單（每行一門，可混合官網網址、百度／Google 雲端連結或純課名）跟收藏比對。

不碰資料庫：呼叫端傳入課程清單，因此可以安全地在背景執行緒執行。
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Callable, Iterator
import unicodedata

from courseshelf.models import Course
from courseshelf.url_parser import normalize_cloud_url_for_compare, normalize_url_for_compare


class CheckCategory(str, Enum):
    OWNED = "owned"  # 確定已擁有：網址或雲端連結完全命中已購課程
    SIMILAR = "similar"  # 疑似撞課：名稱與已購課程高度相似
    WISHLIST = "wishlist"  # 已在願望清單（尚未購買）
    NOT_OWNED = "not_owned"  # 未購買


CATEGORY_ORDER = (CheckCategory.OWNED, CheckCategory.SIMILAR, CheckCategory.WISHLIST, CheckCategory.NOT_OWNED)

MATCH_URL = "url"
MATCH_CLOUD = "cloud"
MATCH_NAME = "name"

SIMILAR_THRESHOLD = 0.6
MAX_MATCHES = 3


_GDRIVE_ID_RE = re.compile(r"^https://drive\.google\.com/(?:file/d/|drive/folders/|open\?id=)([\w-]+)$")


def cloud_keys(url: str) -> set[str]:
    """雲端連結的比對鍵：標準化網址；Google 雲端另外加上檔案／資料夾 ID（open?id= 與 /file/d/ 寫法視為同一個）。"""
    key = normalize_cloud_url_for_compare(url)
    if not key:
        return set()
    keys = {key}
    m = _GDRIVE_ID_RE.match(key)
    if m:
        keys.add(f"gdrive-id:{m.group(1)}")
    return keys


@dataclass(frozen=True)
class CheckQuery:
    line: str  # 原始那一行（複製未購買清單時原樣輸出）
    name: str  # 去掉網址後剩下的課名文字
    urls: tuple[str, ...]


@dataclass(frozen=True)
class CheckMatch:
    course: Course
    score: float  # 0～1；網址命中為 1
    kind: str  # MATCH_URL／MATCH_CLOUD／MATCH_NAME


@dataclass
class CheckResult:
    query: CheckQuery
    category: CheckCategory
    matches: list[CheckMatch] = field(default_factory=list)


# ----------------------------------------------------------------------
# 解析輸入
# ----------------------------------------------------------------------

_URL_RE = re.compile(
    r"(?:https?://|(?<![\w.])(?:pan\.baidu\.com|yun\.baidu\.com|drive\.google\.com)/)[^\s<>\"'，。；、（）【】「」]+",
    re.IGNORECASE,
)
_SECRET_ONLY_RE = re.compile(
    r"^(?:提取[碼码]|訪問[碼码]|访问[碼码]|密[碼码]|解[壓压]縮?密?[碼码]|解[壓压]縮?|壓縮密?[碼码]|压缩密?[碼码]|pwd|passcode|password|[鏈链]接|link)"
    r"\s*[:：=]?\s*\S*$",
    re.IGNORECASE,
)
_LIST_MARKER_RE = re.compile(r"^\s*(?:[-*•·●▪◦>]+|\d{1,4}\s*[.)、．:：]|[（(]\d{1,4}[)）]|\[\d{1,4}\])\s*")
_LABEL_PREFIX_RE = re.compile(r"^(?:[鏈链]接|網址|网址|課程|课程|名稱|名称|link|url)\s*[:：]\s*", re.IGNORECASE)
_TRAILING_SECRET_RE = re.compile(
    r"\s*(?:提取[碼码]|訪問[碼码]|访问[碼码]|密[碼码]|pwd)\s*[:：=]?\s*[A-Za-z0-9]{3,16}\s*$", re.IGNORECASE
)


def _clean_url(url: str) -> str:
    url = url.rstrip(").,;!?]}'\"")
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return url


def parse_check_lines(text: str) -> list[CheckQuery]:
    """每行一門課。只有提取碼／密碼的行會略過；完全相同的課（同網址或同名）只保留第一行。"""
    out: list[CheckQuery] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        urls = tuple(_clean_url(m.group(0)) for m in _URL_RE.finditer(line))
        rest = _URL_RE.sub(" ", line)
        rest = _TRAILING_SECRET_RE.sub("", rest)
        rest = _LIST_MARKER_RE.sub("", rest)
        rest = _LABEL_PREFIX_RE.sub("", rest.strip())
        name = re.sub(r"\s+", " ", rest).strip(" \t|｜:：-—–,，;；")
        if not urls and (not name or _SECRET_ONLY_RE.match(line)):
            continue
        key = "|".join(sorted(normalize_cloud_url_for_compare(u) for u in urls)) or normalize_name(name)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(CheckQuery(line=line, name=name, urls=urls))
    return out


# ----------------------------------------------------------------------
# 名稱正規化與相似度
# ----------------------------------------------------------------------

# 常見於課程名稱的簡繁對照（簡體在前）。比對時一律轉成簡體，賣家清單常用簡體、收藏常用繁體也能對上。
_S2T_PAIRS = (
    "课課 画畫 绘繪 进進 阶階 学學 础礎 实實 战戰 设設 计計 场場 动動 观觀 颜顏 级級 体體 构構 图圖 线線 涂塗 风風 写寫 质質 头頭 发發 发髮 "
    "饰飾 机機 创創 视視 频頻 讲講 师師 习習 练練 专專 业業 综綜 译譯 软軟 术術 艺藝 结結 灯燈 层層 笔筆 数數 码碼 应應 从從 开開 门門 "
    "选選 简簡 单單 张張 侧側 势勢 态態 绪緒 气氣 围圍 筑築 宝寶 属屬 肤膚 织織 兽獸 龙龍 鸟鳥 马馬 鱼魚 猫貓 树樹 叶葉 云雲 电電 脑腦 "
    "游遊 戏戲 产產 广廣 韩韓 国國 欧歐 东東 时時 间間 长長 达達 节節 带帶 赠贈 买買 卖賣 价價 钱錢 号號 网網 盘盤 链鏈 载載 压壓 缩縮 "
    "历歷 读讀 书書 记記 认認 识識 这這 个個 们們 为為 与與 对對 将將 还還 没沒 会會 后後 里裡 么麼 来來 过過 说說 话話 见見 现現 际際 "
    "无無 尽盡 极極 华華 丽麗 梦夢 骑騎 枪槍 剑劍 弹彈 车車 舰艦 飞飛 轮輪 换換 变變 状狀 阴陰 调調 补補 雕雕 众眾 亚亞 场場 环環 "
    "传傳 统統 现現 资資 讯訊 汉漢 语語 词詞 声聲 乐樂 剧劇 摄攝 镜鏡 胶膠 贴貼 册冊 页頁 键鍵 鼠鼠 标標 签簽 组組 织織 连連 续續 "
    "辑輯 剪剪 辅輔 导導 测測 试試 题題 类類 别別 种種 广廣 总總 览覽 纹紋 质質 炼煉 铅鉛 钢鋼 铁鐵 银銀 铜銅 锐銳 锋鋒 齿齒 "
    "妆妝 庄莊 发髮 须鬚 胡鬍 脸臉 颈頸 肩肩 臂臂 腰腰 脚腳 迹跡 闪閃 烁爍 晕暈 渐漸 叠疊 扩擴 缘緣 净淨 浅淺 浓濃 湿濕 润潤 "
    "边邊 虚虛 质質 场場 剧劇 饭飯 吃吃 盖蓋 帘簾 窗窗 墙牆 厅廳 楼樓 园園 宫宮 庙廟 塔塔 桥橋 岛島 岩岩 沙沙 冰冰 雾霧 雷雷 "
    "伞傘 灵靈 怀懷 恋戀 爱愛 亲親 宠寵 战戰 枪槍 炮砲 军軍 帅帥 赛賽 队隊 员員 务務 购購 费費 优優 惠惠 双雙 两兩 万萬 亿億 制製 范範 板闆 只隻 台臺 干幹 后後 准準 系係 系繫 "
)


def _build_t2s() -> dict[int, str]:
    table: dict[int, str] = {}
    for pair in _S2T_PAIRS.split():
        if len(pair) == 2 and pair[0] != pair[1]:
            table[ord(pair[1])] = pair[0]
    return table


_T2S = _build_t2s()
_NOISE_RE = re.compile(r"[\s\W_]+", re.UNICODE)


def normalize_name(text: str) -> str:
    """全形轉半形、轉小寫、繁轉簡（常用字）、去掉空白與標點，只留文字。"""
    text = unicodedata.normalize("NFKC", text or "").casefold().translate(_T2S)
    return _NOISE_RE.sub("", text)


def _bigrams(text: str) -> set[str]:
    if len(text) < 2:
        return {text} if text else set()
    return {text[i : i + 2] for i in range(len(text) - 1)}


def name_similarity(a: str, b: str) -> float:
    """兩個已正規化名稱的相似度：字元雙連詞的 Dice 係數；短的（≥4 字）完整包含在長的裡面則至少 0.85。"""
    if not a or not b:
        return 0.0
    ga, gb = _bigrams(a), _bigrams(b)
    return CourseIndex._score(a, len(ga), b, len(gb), len(ga & gb))


class CourseIndex:
    """預先算好網址與名稱雙連詞的倒排索引：批次比對時每行只會碰到有共同字詞的課程，500＋門也很快。"""

    def __init__(self, courses: list[Course]) -> None:
        self.by_url: dict[str, list[Course]] = {}
        self.by_cloud: dict[str, list[Course]] = {}
        self.courses = list(courses)
        self._names: list[tuple[str, str]] = []  # (課名, 講師＋課名)
        self._sizes: list[tuple[int, int]] = []
        self._grams_title: dict[str, list[int]] = {}
        self._grams_full: dict[str, list[int]] = {}
        for i, c in enumerate(self.courses):
            key = normalize_url_for_compare(c.url)
            if key:
                self.by_url.setdefault(key, []).append(c)
            for u in [c.url, *c.all_source_urls()]:
                for ck in cloud_keys(u):
                    lst = self.by_cloud.setdefault(ck, [])
                    if c not in lst:
                        lst.append(c)
            title = normalize_name(c.title)
            full = normalize_name(f"{c.instructor}{c.title}")
            gt, gf = _bigrams(title), _bigrams(full)
            self._names.append((title, full))
            self._sizes.append((len(gt), len(gf)))
            for g in gt:
                self._grams_title.setdefault(g, []).append(i)
            for g in gf:
                self._grams_full.setdefault(g, []).append(i)

    def url_matches(self, urls: tuple[str, ...]) -> list[CheckMatch]:
        found: dict[int, CheckMatch] = {}
        for u in urls:
            for c in self.by_url.get(normalize_url_for_compare(u), []):
                found.setdefault(c.id, CheckMatch(c, 1.0, MATCH_URL))
            for ck in cloud_keys(u):
                for c in self.by_cloud.get(ck, []):
                    found.setdefault(c.id, CheckMatch(c, 1.0, MATCH_CLOUD))
        return list(found.values())

    @staticmethod
    def _score(q: str, nq: int, other: str, n_other: int, shared: int) -> float:
        if q == other:
            return 1.0
        dice = 2 * shared / (nq + n_other)
        # 短的整串包含在長的裡面時，短的所有雙連詞都會是共同的；只有這時才需要做字串比對
        if shared == min(nq, n_other):
            short, long_ = (q, other) if len(q) <= len(other) else (other, q)
            if len(short) >= 4 and short in long_:
                dice = max(dice, 0.85)
        return dice

    def similar_pairs(
        self,
        threshold: float,
        other_instructor_threshold: float,
        *,
        progress: Callable[[int, int], None] | None = None,
        cancel_requested: Callable[[], bool] = lambda: False,
    ) -> Iterator[tuple[int, int, float]]:
        """整個清單兩兩比對課名，回傳（位置, 位置, 相似度）。中途取消就提早結束。

        兩門課的講師都有填、又不相同時改用較高的門檻；只有一邊有填講師時，也比對「講師＋課名」，
        因為另一邊可能把講師寫在課名裡。
        """
        teachers = [normalize_name(c.instructor) for c in self.courses]
        total = len(self.courses)
        for i, (title, full) in enumerate(self._names):
            if cancel_requested():
                return
            shared_t = self._shared_after(i, title, self._grams_title)
            shared_f = self._shared_after(i, full, self._grams_full)
            for j in sorted(shared_t.keys() | shared_f.keys()):
                other_title, other_full = self._names[j]
                n, m = self._sizes[i], self._sizes[j]
                limit = threshold
                if teachers[i] and teachers[j] and teachers[i] != teachers[j]:
                    limit = other_instructor_threshold
                score = self._score(title, n[0], other_title, m[0], shared_t[j]) if j in shared_t else 0.0
                if bool(teachers[i]) != bool(teachers[j]) and j in shared_f:
                    score = max(score, self._score(full, n[1], other_full, m[1], shared_f[j]))
                if score >= limit:
                    yield i, j, score
            if progress is not None:
                progress(i + 1, total)

    @staticmethod
    def _shared_after(i: int, name: str, grams: dict[str, list[int]]) -> dict[int, int]:
        """名稱 i 和排在它後面的每門課，各有幾個共同的雙連詞。"""
        shared: dict[int, int] = {}
        for g in _bigrams(name):
            members = grams.get(g, [])
            for j in members[bisect_right(members, i) :]:
                shared[j] = shared.get(j, 0) + 1
        return shared

    def name_matches(self, name: str, *, threshold: float = SIMILAR_THRESHOLD, limit: int = MAX_MATCHES) -> list[CheckMatch]:
        q = normalize_name(name)
        if len(q) < 2:
            return []
        qg = _bigrams(q)
        nq = len(qg)
        shared_t: dict[int, int] = {}
        shared_f: dict[int, int] = {}
        for g in qg:
            for i in self._grams_title.get(g, ()):
                shared_t[i] = shared_t.get(i, 0) + 1
            for i in self._grams_full.get(g, ()):
                shared_f[i] = shared_f.get(i, 0) + 1
        scored: list[CheckMatch] = []
        for i in shared_t.keys() | shared_f.keys():
            title, full = self._names[i]
            n_title, n_full = self._sizes[i]
            score = max(
                self._score(q, nq, title, n_title, shared_t.get(i, 0)) if title else 0.0,
                self._score(q, nq, full, n_full, shared_f.get(i, 0)) if full else 0.0,
            )
            if score >= threshold:
                scored.append(CheckMatch(self.courses[i], round(score, 3), MATCH_NAME))
        scored.sort(key=lambda m: (-m.score, m.course.id))
        return scored[:limit]


def classify(query: CheckQuery, index: CourseIndex, *, threshold: float = SIMILAR_THRESHOLD) -> CheckResult:
    exact = index.url_matches(query.urls)
    owned_exact = [m for m in exact if not m.course.is_wishlist]
    if owned_exact:
        return CheckResult(query, CheckCategory.OWNED, owned_exact)
    similar = [m for m in index.name_matches(query.name, threshold=threshold) if all(m.course is not e.course for e in exact)]
    if any(not m.course.is_wishlist for m in similar):
        return CheckResult(query, CheckCategory.SIMILAR, [*exact, *similar][:MAX_MATCHES])
    if exact or similar:
        return CheckResult(query, CheckCategory.WISHLIST, [*exact, *similar][:MAX_MATCHES])
    return CheckResult(query, CheckCategory.NOT_OWNED, [])


def check_queries(
    queries: list[CheckQuery],
    courses: list[Course],
    *,
    threshold: float = SIMILAR_THRESHOLD,
    progress: Callable[[int, int], None] | None = None,
    cancel_requested: Callable[[], bool] | None = None,
) -> list[CheckResult]:
    index = CourseIndex(courses)
    results: list[CheckResult] = []
    total = len(queries)
    for i, q in enumerate(queries, start=1):
        if cancel_requested is not None and cancel_requested():
            break
        results.append(classify(q, index, threshold=threshold))
        if progress is not None:
            progress(i, total)
    return results


def check_text(text: str, courses: list[Course], **kwargs) -> list[CheckResult]:
    return check_queries(parse_check_lines(text), courses, **kwargs)


def group_results(results: list[CheckResult]) -> dict[CheckCategory, list[CheckResult]]:
    groups: dict[CheckCategory, list[CheckResult]] = {cat: [] for cat in CATEGORY_ORDER}
    for r in results:
        groups[r.category].append(r)
    return groups


def not_owned_text(results: list[CheckResult], *, include_wishlist: bool = True) -> str:
    """「未購買」的原始行（預設包含只在願望清單裡的），可直接貼回給賣家。"""
    wanted = {CheckCategory.NOT_OWNED} | ({CheckCategory.WISHLIST} if include_wishlist else set())
    return "\n".join(r.query.line for r in results if r.category in wanted)
