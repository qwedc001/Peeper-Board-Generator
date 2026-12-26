"""为榜单和用户名片的 Footer 组件提供来源、时间、提示和版权信息。"""

from dataclasses import dataclass
from datetime import datetime

from easy_pixie import DataProvider

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.utils import rand_tips

GENERATOR_NAME = "Peeper Board Generator"


@dataclass
class FooterProvider(DataProvider):
    """榜单按配置读取提示，名片只提供数据来源。"""

    source: str
    cutoff: datetime | None = None
    config: Config | None = None

    def provide(self, *, note="", caption="", detailed=False) -> dict:
        tip = ""
        if self.config is not None:
            try:
                tip = rand_tips(self.config)
            except FileNotFoundError:
                # 独立调用时工作目录可能没有提示文件。
                pass
        time = (
            f"Data cutoff {self.cutoff:%Y/%m/%d %H:%M:%S}"
            if self.cutoff
            else f"Generated at {datetime.now():%Y/%m/%d %H:%M:%S}"
        )
        suffix = "." if detailed else ""
        return {
            "generator": GENERATOR_NAME if detailed else f"{GENERATOR_NAME} {VERSION_INFO}",
            "version": VERSION_INFO,
            "copyright": IMAGE_COPYRIGHT,
            "source": f"From {self.source}{suffix}" if self.source else "",
            "time": time + suffix,
            "tip": tip,
            "note": note,
            "caption": caption + suffix if caption else "",
            "detailed": detailed,
        }
