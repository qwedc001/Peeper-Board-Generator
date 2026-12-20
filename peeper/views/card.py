"""Reusable user card image handling and text wrapping."""

import logging
import tempfile
from pathlib import Path

import pixie

from peeper.config import Config
from peeper.errors import PeeperError
from peeper.models import UserCardInfo
from peeper.utils import fetch_url
from peeper.views.base import RoundedRenderer
from peeper.views.canvas import Canvas


def download_image(url: str) -> pixie.Image | None:
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image.png"
            path.write_bytes(fetch_url(url, method="get").content)
            return pixie.read_image(str(path))
    except (OSError, PeeperError, pixie.PixieError, ValueError) as exc:
        logging.getLogger(__name__).warning("加载名片图片失败 (%s)", type(exc).__name__)
        return None


class CardView(RoundedRenderer):
    def __init__(self, config: Config, info: UserCardInfo, img_path: str = ""):
        super().__init__(config)
        self.info = info
        self.avatar = download_image(info.avatar_url)
        self.icon = download_image(info.logo_url)
        if self.icon is None and img_path and Path(img_path).is_file():
            self.icon = self.load_img_resource(img_path)

    @staticmethod
    def picture(c: Canvas, image: pixie.Image | None, x, y, size, radius=0):
        if image is None:
            return
        edge = min(image.width, image.height)
        tile = image.sub_image(
            (image.width - edge) // 2, (image.height - edge) // 2, edge, edge
        )
        size = int(size)
        tile = tile.resize(size, size)
        if radius:
            r = min(size / 2, radius)
            mask = pixie.Mask(size, size)
            shape = pixie.Path()
            shape.rounded_rect(0, 0, size, size, r, r, r, r)
            mask.fill_path(shape)
            tile.mask_draw(mask)
        c.image.draw(tile, pixie.translate(x, y))
