"""将榜单数据和站点标志绑定到 XML 的 BoardView。"""

from easy_pixie import Layout, template

from .logo import logo_image
from .providers.board_data_provider import BoardDataProvider


class BoardLayout(Layout):
    entry = "BoardView"
    width_key = "width"

    def __init__(self, path, config, model, img_path, separate_columns=True):
        views = template(path)
        provider = BoardDataProvider(config, model, views.resources, separate_columns)
        super().__init__(views, provider)
        self.img_path = img_path

    def prepare(self, data: dict) -> None:
        props = self.views.resources
        if "dimen.logo" in props:
            ink = data.get("accent") or props.get("color.ink", "#111111")
            side = int(props["dimen.logo"])
            font = self.views.fonts.brush("H", int(props.get("dimen.logoFont", side)))
            data["logo"] = logo_image(self.img_path, side, font, ink)
