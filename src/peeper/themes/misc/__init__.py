"""Misc 只在绑定视图时选一次颜色，预览可以显式固定选项。"""

from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel

from ..base import BaseTheme, RenderContext, ViewModel
from . import palette


class MiscTheme(BaseTheme):
    board_options = ("gradient", "reverse")
    card_options = ("accent_color",)

    def fields(self, model: ViewModel, context: RenderContext) -> dict:
        options = context.options
        if isinstance(model, BoardViewDataModel):
            if "gradient" in options:
                number = int(options["gradient"])
                if not 1 <= number <= len(palette.gradients()):
                    raise ValueError(f"渐变编号应在 1 到 {len(palette.gradients())} 之间")
                gradient = palette.gradients()[number - 1]
                if options.get("reverse"):
                    gradient = gradient._replace(colors=gradient.colors[::-1])
            else:
                gradient = palette.pick_gradient(context.rng)
            return {"palette": gradient}

        explicit = model.accent_color if isinstance(model, UserCardInfo) else ""
        color = options.get("accent_color") or explicit
        accent = palette.normalize_accent(color)
        if options.get("accent_color") and not accent:
            raise ValueError("主题色请用十六进制，例如 #0072FF")
        return {"accent": accent or palette.pick_accent(context.rng)}
