"""榜单排版和按展示名查询共用的字素规则。"""

from unicodedata import normalize

import regex

_CONTROLS = regex.compile(r"(?V1)[\p{Default_Ignorable_Code_Point}&&\p{GCB=Control}]")
_IGNORABLE = regex.compile(r"\p{Default_Ignorable_Code_Point}")


def visible_name(name: str, *, for_lookup: bool = False) -> str:
    # 显示时保留组合字素中的连接符与变体选择符。预留后缀和反查时不能靠这些字符区分用户。
    remove = _IGNORABLE if for_lookup else _CONTROLS
    cleaned = normalize("NFC", remove.sub("", name))
    return " ".join(cleaned.split())


def middle_ellipsis(parts: list[str], keep: int) -> str:
    """从首尾保留指定数量的字素。奇数时末尾多留一个。"""
    return "".join(parts[: keep // 2]) + "…" + "".join(parts[len(parts) - (keep + 1) // 2 :])


def matches_handle(name: str, shown: str) -> bool:
    if name == shown:
        return True
    if "…" not in shown:
        return False
    keep = len(regex.findall(r"\X", shown)) - 1
    parts = regex.findall(r"\X", name)
    # 必须能同时核对首尾，不能只凭一个省略号和 UID 查询。
    return 2 <= keep < len(parts) and middle_ellipsis(parts, keep) == shown


def matches_label(candidate: str, query: str) -> bool:
    """query 已按查询规则规整。必须先按原姓名的字素截断，再忽略连接符。"""
    key = visible_name(candidate, for_lookup=True)
    if key == query:
        return True
    if "…" not in query:
        return False
    visible = visible_name(candidate)
    if key == visible:
        return matches_handle(visible, query)
    # 手输时组合表情可能拆成多个字素，无法从查询串的字素数推断保留长度。
    parts = regex.findall(r"\X", visible)
    for keep in range(2, len(parts)):
        label = visible_name(middle_ellipsis(parts, keep), for_lookup=True)
        if label == query:
            return True
        if len(label) > len(query):
            break
    return False
