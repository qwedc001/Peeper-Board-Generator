"""朝夕的场景时钟可独立于图中显示的出图时间。"""

from datetime import time

from ..base import BaseTheme, RenderContext, ViewModel


class HorizonTheme(BaseTheme):
    board_options = card_options = ("sky_time",)

    def fields(self, model: ViewModel, context: RenderContext) -> dict:
        sky_time = context.options.get("sky_time")
        return {"sky_time": time.fromisoformat(sky_time) if sky_time is not None else context.now.time()}
