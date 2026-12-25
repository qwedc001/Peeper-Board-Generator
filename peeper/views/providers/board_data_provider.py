"""绑定 BoardView 的共享内容，并根据模板资源选择展示方式。"""

from collections.abc import Mapping
from dataclasses import dataclass

from easy_pixie import DataProvider

from peeper.config import Config
from peeper.models import BoardModel

from . import canvas_width
from .board_content import BoardContent, Summary
from .board_sections import balanced_sections
from .board_tables import Table, TableBinding, grouped_columns
from .footer_provider import FooterProvider
from .palette import board_palette


@dataclass
class BoardDataProvider(DataProvider):
    """每次绑定都读取当前模型，表格和分栏区块使用同一组排名。"""

    config: Config
    model: BoardModel
    resources: Mapping[str, str]
    separate_columns: bool = True

    @property
    def name(self):
        return self.config.get_config()["board_name"]

    def _content(self):
        return BoardContent(self.model, self.separate_columns)

    @property
    def alias(self):
        return self._content().alias

    @property
    def title(self):
        return self._content().title

    @property
    def note(self):
        return self._content().note()

    @property
    def tables(self):
        return self._content().tables

    def provide(self) -> dict:
        board = self._content()
        props = self.resources
        flow = props.get("string.flow")
        date = f"{self.model.target:%Y.%m.%d}"
        name = self.name
        footer = FooterProvider(name, self.model.snapshot_at, self.config)
        tables = board.tables
        columns = max(table.columns for table in tables)
        data = {
            "name": name,
            "model": self.model,
            "title": board.title,
            "date": date,
            "date_label": f"{date} · {name}",
            "weekday": "星期" + "一二三四五六日"[self.model.target.weekday()],
            "tables": [self._bind_table(table) for table in tables],
            "columns": columns,
            "summary": board.summary,
        }
        if flow == "balanced":
            palette = board_palette()
            data.update(
                palette,
                **_balanced_dimensions(props, columns),
                sections=list(balanced_sections(board)),
                subtitle=f"{date}  {name} Rank List",
                footer=footer.provide(caption=palette["gradient"].name, detailed=True),
            )
        else:
            expansion = (columns - 1) * int(props.get("dimen.columnExpansion", 264))
            data.update(
                width=canvas_width(props, expansion),
                expansion=expansion,
                footer=footer.provide(note=board.note()),
            )
            if flow == "paired":
                data["groups"] = list(grouped_columns(tables, self.separate_columns))
            if board.summary:
                data.update(_summary_bindings(board.summary))
        return data

    def _bind_table(self, table: Table) -> TableBinding:
        props = self.resources
        if props.get("string.flow") == "paired":
            return TableBinding(table)
        size = "dimen.multi" if table.columns > 1 else "dimen.single"
        accent = "color.alternate" if self.model.verdict != "Accepted" else "color.accent"
        return TableBinding(
            table,
            size=int(props.get(size, 36)),
            accent=props.get(accent),
            omitted=f"另有 {table.omitted} " + props.get("string.omitted", "条未显示")
            if table.omitted
            else "",
        )


def _balanced_dimensions(props, columns: int) -> dict:
    """列间距仅出现在相邻两列之间，末尾留白与两边边距单独计入。"""
    width = int(props.get("dimen.columnWidth", 1024))
    gap = int(props.get("dimen.columnGap", 32))
    end = int(props.get("dimen.columnEnd", 0))
    margin = int(props.get("dimen.margin", 128))
    side = margin - int(props.get("dimen.inset", 0))
    return {
        "width": columns * width + (columns - 1) * gap + end + 2 * margin,
        "board_padding": (margin, side, 0, side),
    }


def _summary_bindings(summary: Summary):
    """保留表格布局的顶层摘要字段。"""
    stats = summary.stats
    title, users = stats.popular_problem
    return {
        "metrics": [
            {"label": "提交总数", "value": stats.total_submits},
            {"label": "提交人数", "value": stats.users_submitted},
            {"label": "通过率", "value": f"{stats.ac_rate:.2%}" if stats.total_submits else "—"},
            {"label": "平均分", "value": f"{stats.avg_score:.2f}" if stats.total_submits else "—"},
        ],
        "feature": summary.feature,
        "champion": summary.model.mode == "full" and bool(stats.total_board),
        "hours": [(count, rate) for rate, count in summary.hourly],
        "popular": title if users else "暂无提交",
        "users": f"{users} 人提交" if users else "",
        "details": summary.details,
    }
