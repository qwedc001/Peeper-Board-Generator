"""用当前渲染器测量文字。宽度缓存和重名判定的生命周期限于一张图。"""

from collections.abc import Callable, Sequence
from html import escape
from itertools import groupby

import regex

from peeper.models.view.board import DetailName
from peeper.statistics.ranking import DisplayName
from peeper.utils.text import matches_handle, middle_ellipsis

from .engine import Engine


def _largest(low: int, high: int, fits: Callable[[int], bool]) -> int:
    """在给定范围内取能放下的最大整数，至少保留 low。"""
    while low < high:
        mid = (low + high + 1) // 2
        if fits(mid):
            low = mid
        else:
            high = mid - 1
    return low


class Typography:
    def __init__(self, engine: Engine, family: str = "Na1coSans", kerning: str = "auto"):
        engine.select_font(family)
        self._engine = engine
        self.family = family
        self.kerning = kerning
        self._widths: dict[tuple[str, int, int], float] = {}
        self._names: dict[bytes, set[str]] = {}
        self._qualified: set[str] = set()

    def _measure(self, value: str, size: int, weight: int, width: int | None = None):
        # 保留单独测量的分隔符、题数和 UID 前的空格。
        wrap = "overflow-wrap:anywhere" if width else "white-space:pre"
        style = f"{wrap};font:{weight} {size}px {self.family};font-kerning:{self.kerning}"
        html = f'<span style="{style}">{escape(value)}</span>'
        return self._engine.measure(html, width)

    def width(self, value: str | int, size: int, weight: int = 900) -> float:
        key = (str(value), size, weight)
        if key not in self._widths:
            self._widths[key] = self._measure(*key).width
        return self._widths[key]

    def fit_size(self, value: str | int, width: float, size: int, minimum: int, weight: int = 900) -> int:
        if self.width(value, size, weight) <= width:
            return size
        return _largest(minimum, size - 1, lambda n: self.width(value, n, weight) <= width)

    def ellipsize(
        self, value: str, width: float, size: int, weight: int = 900, lines: int = 1, *, middle: bool = True
    ) -> str:
        """按完整字素截断。多行标题沿用引擎的断行，只缩短末行。"""
        if not value or width <= 0:
            return ""
        # CSS 会折叠普通空白。先规整输入，否则保留空格的测量器会把换行当成多行。
        value = regex.sub(r"[ \r\n\t\f]+", " ", value).strip(" ")
        if self.width(value, size, weight) <= width:
            return value
        if self.width("…", size, weight) > width:
            return ""

        def line_lengths(content: str) -> list[int]:
            # 同一行内的不同书写方向会让 Takumi 返回多段文字。按行累计字符数，
            # 从原文取前缀，避免把视觉排列顺序当成原文顺序。
            runs = self._measure(content, size, weight, int(width)).runs
            return [sum(len(run.text) for run in row) for _, row in groupby(runs, key=lambda r: r.y)]

        prefix = ""
        if lines > 1:
            lengths = line_lengths(value)
            if len(lengths) <= lines:
                return value
            tail = value
            for length in lengths[: lines - 1]:
                tail = tail[length:].lstrip(" ")
            prefix = value[: len(value) - len(tail)]
            value = tail

        parts = regex.findall(r"\X", value)

        def shorten(n):
            if not middle:
                return "".join(parts[:n]) + "…"
            return middle_ellipsis(parts, n)

        def fits(n):
            # 省略号会改变标点附近的断行，必须连同前文一起复测。
            if lines > 1:
                return len(line_lengths(prefix + shorten(n))) <= lines
            return self.width(shorten(n), size, weight) <= width

        return prefix + shorten(_largest(0, len(parts) - 1, fits))

    def username(
        self, user: DisplayName, width: float, size: int, weight: int, suffix_size: int | None = None
    ) -> tuple[str, str]:
        """UID 在同一张图内统一显示，名字按每次出现的位置单独适配。"""
        suffix = ""
        full_width = width
        name = user.visible
        if user.ambiguous:
            self._qualified.add(user.uid)
        if user.uid in self._qualified:
            suffix = user.uid_suffix.strip()
            if suffix_size is None:
                width -= self.width(suffix, size, weight) + 0.24 * size
            else:
                width -= self.width(suffix, suffix_size, 500) + 8
        handle = self.ellipsize(name, width, size, weight)
        if not matches_handle(name, handle):
            if suffix:
                # 并排放不下可供反查的姓名首尾时，让 UID 换行。
                handle = self.ellipsize(name, full_width, size, weight)
            if not matches_handle(name, handle):
                # 组合表情可能占据半栏以上。保留两端的完整字素，由模板缩小字号。
                parts = regex.findall(r"\X", name)
                handle = middle_ellipsis(parts, 2) if len(parts) > 2 else name
                if self.width(handle, 12, weight) > full_width:
                    handle = ""  # 最小字号仍放不下时只展示 UID。
        # 用同样的字号、字重比较截断后的姓名，覆盖零宽字符及不同字符共用缺字方框的情况。
        style = (
            "min-width:1px;min-height:1px;white-space:pre;"
            f"font:500 24px {self.family};font-kerning:{self.kerning}"
        )
        mask = self._engine.text_mask(f'<span style="{style}">{escape(handle)}</span>') if handle else b""
        self._names.setdefault(mask, set()).add(user.uid)
        return handle, suffix

    def resolve_names(self) -> bool:
        """收集截断后重名的不同 UID，通知模板是否需要再填一次正文。"""
        collisions = {
            uid for mask, group in self._names.items() if len(group) > 1 or not any(mask) for uid in group
        }
        self._names.clear()
        new = collisions - self._qualified
        self._qualified.update(new)
        return bool(new)

    def detail_lines(self, items: Sequence[str | DetailName], width: int, size: int, weight: int) -> list[str]:
        """明细按完整短语换行，避免行首出现分隔符，或把姓名和题数分开。"""
        lines = []
        line = ""
        for item in items:
            if isinstance(item, DetailName):
                space = width - self.width(item.suffix, size, weight)
                handle, uid = self.username(item.user, space, size, weight)
                part = " ".join(filter(None, (handle, uid))) + item.suffix
            else:
                part = self.ellipsize(item, width, size, weight, middle=False)
            if not part:
                continue
            joined = f"{line} · {part}" if line else part
            if line and self.width(joined, size, weight) > width:
                lines.append(line)
                line = part
            else:
                line = joined
        if line:
            lines.append(line)
        return lines
