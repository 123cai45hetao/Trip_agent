"""城市名校验：识别疑似写错的城市名并给出确认建议（#4）。

策略（不是白名单拦截）：
- 已知城市（知识库 30 城 + 常见城市/目的地）与常见区域名（川西/西藏等）直接放行；
- 不在已知表、但和某个已知城市只差 1 个字 → 视为疑似错字，返回建议城市让用户确认；
- 用户坚持原写法（同一串再发一次）→ 不再拦，按未收录城市照旧走网页检索；
- 认不出相近城市的写法原样保留，不误伤小众目的地。
"""
from __future__ import annotations

import re

from app.knowledge.base import list_cities

_AFFIRMATIVE_RE = re.compile(
    r"^(?:对|是|是的|对呀|对的|没错|嗯|嗯嗯|可以|好|好的|就这个|就是它|是它|是的呀|对的呀|嗯对|行)"
    r"[呀啊吧了的~～!！。.\s]*$"
)


def is_affirmative(text: str) -> bool:
    """用户是否只在确认/肯定（用于“您想去的是不是「杭州」？”之后的“对/是的”）。"""
    t = str(text or "").strip()
    if not t or len(t) > 8:
        return False
    if any(w in t for w in ("不是", "不对", "错", "不")):
        return False
    return bool(_AFFIRMATIVE_RE.match(t))

# 常见区域/大目的地：不是具体城市，但也不能当错字拦（如“西藏”只和“西安”差一个字）
REGION_NAMES = frozenset({
    "西藏", "新疆", "云南", "四川", "贵州", "广西", "广东", "福建", "浙江", "江苏",
    "安徽", "江西", "湖南", "湖北", "河南", "河北", "山东", "山西", "陕西", "甘肃",
    "青海", "宁夏", "内蒙古", "辽宁", "吉林", "黑龙江", "海南", "台湾", "香港", "澳门",
    "川西", "川藏", "滇西", "滇南", "黔东南", "湘西", "江南", "华东", "华南", "华北",
    "西南", "西北", "东北", "中原", "沿海", "江浙沪", "珠三角", "长三角",
})

# 常见境外目的地：避免“东京→北京”这类误报
OVERSEAS_NAMES = frozenset({
    "东京", "大阪", "京都", "北海道", "首尔", "济州岛", "曼谷", "清迈", "普吉岛",
    "新加坡", "吉隆坡", "巴厘岛", "巴黎", "伦敦", "罗马", "悉尼", "墨尔本", "纽约",
    "洛杉矶", "旧金山", "迪拜", "马尔代夫", "伊斯坦布尔",
})

# 常见城市/目的地（按热门程度大致排序，歧义时优先给靠前的建议）。知识库 30 城会再补进来。
_COMMON_CITIES = (
    "北京 上海 广州 深圳 杭州 成都 重庆 西安 南京 武汉 长沙 厦门 青岛 三亚 昆明 大理 丽江 苏州 天津 沈阳 大连 哈尔滨 长春 济南 郑州 福州 南昌 合肥 贵阳 南宁 海口 拉萨 兰州 西宁 银川 乌鲁木齐 呼和浩特 太原 石家庄 宁波 无锡 温州 珠海 佛山 东莞 中山 惠州 汕头 泉州 烟台 威海 泰安 曲阜 洛阳 开封 扬州 徐州 常州 南通 绍兴 嘉兴 金华 台州 湖州 舟山 黄山 景德镇 上饶 九江 赣州 桂林 北海 柳州 遵义 安顺 六盘水 香格里拉 西双版纳 景洪 腾冲 保山 玉溪 曲靖 乐山 绵阳 宜宾 泸州 德阳 南充 达州 眉山 雅安 西昌 康定 稻城 九寨沟 广元 遂宁 内江 自贡 攀枝花 广安 巴中 资阳 阿坝 张家界 凤凰 湘潭 株洲 衡阳 岳阳 常德 郴州 怀化 韶山 邵阳 益阳 永州 娄底 宜昌 襄阳 十堰 荆州 黄石 黄冈 孝感 咸宁 恩施 神农架 安阳 新乡 许昌 南阳 信阳 商丘 周口 平顶山 焦作 濮阳 鹤壁 漯河 三门峡 济源 潍坊 淄博 临沂 济宁 日照 东营 聊城 枣庄 德州 菏泽 滨州 唐山 秦皇岛 邯郸 保定 廊坊 沧州 衡水 邢台 张家口 承德 包头 鄂尔多斯 赤峰 呼伦贝尔 满洲里 鞍山 抚顺 本溪 丹东 锦州 营口 盘锦 葫芦岛 吉林市 延吉 四平 通化 白山 松原 白城 齐齐哈尔 牡丹江 佳木斯 大庆 伊春 黑河 芜湖 马鞍山 安庆 蚌埠 阜阳 淮南 宣城 池州 滁州 六安 漳州 莆田 宁德 龙岩 三明 南平 平潭 宜春 吉安 抚州 鹰潭 萍乡 新余 湛江 肇庆 江门 茂名 韶关 梅州 清远 阳江 河源 云浮 潮州 揭阳 汕尾 玉林 梧州 钦州 防城港 贵港 百色 河池 来宾 崇左 贺州 万宁 文昌 琼海 陵水 儋州 五指山 西昌 六盘水 铜仁 毕节 兴义 凯里 荔波 临沧 楚雄 红河 文山 德宏 怒江 日喀则 林芝 昌都 山南 那曲 阿里 咸阳 延安 宝鸡 汉中 安康 榆林 渭南 铜川 商洛 华山 嘉峪关 酒泉 敦煌 张掖 天水 武威 平凉 庆阳 定西 陇南 临夏 甘南 海东 格尔木 玉树 青海湖 石嘴山 吴忠 固原 中卫 喀什 吐鲁番 伊宁 阿勒泰 库尔勒 阿克苏 和田 克拉玛依 哈密 昌吉 博乐 塔城 石河子 喀纳斯 台北 高雄 台中 台南 花莲 垦丁 昆山 义乌 常熟"
)


def _known_cities_ordered() -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    for name in (*_COMMON_CITIES.split(), *list_cities()):
        n = normalize_city(str(name or ""))
        if n and n not in seen:
            seen.add(n)
            ordered.append(n)
    return tuple(ordered)


def normalize_city(city: str) -> str:
    c = (city or "").strip()
    if len(c) > 2 and c.endswith("市"):
        c = c[:-1]
    return c


_KNOWN = _known_cities_ordered()
_KNOWN_SET = frozenset(_KNOWN)


def is_known_city(city: str) -> bool:
    return normalize_city(city) in _KNOWN_SET


def _within_one_edit(a: str, b: str) -> bool:
    """编辑距离是否恰好为 1（替换/插入/删除一个汉字）。"""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long = (a, b) if la < lb else (b, a)
    i = j = 0
    skipped = False
    while i < len(short) and j < len(long):
        if short[i] == long[j]:
            i += 1
            j += 1
        elif skipped:
            return False
        else:
            skipped = True
            j += 1
    return True


def suggest_city_typo(city: str, *, rejected: str | None = None) -> str | None:
    """疑似写错时返回建议城市；已是已知城市/区域/用户坚持原写法/认不出则返回 None。"""
    c = normalize_city(city)
    if not c or c in REGION_NAMES or c in OVERSEAS_NAMES:
        return None
    if c in _KNOWN_SET:
        return None
    if rejected and normalize_city(rejected) == c:
        return None
    if len(c) < 2:
        return None
    same_len: list[str] = []
    other_len: list[str] = []
    for known in _KNOWN:
        if not _within_one_edit(c, known):
            continue
        (same_len if len(known) == len(c) else other_len).append(known)
    candidates = same_len or other_len
    if not candidates:
        return None
    # 按「常见城市优先表」顺序取第一个（如 常沙→长沙 而不是 常州）；确认句会再让用户核对
    return candidates[0]
