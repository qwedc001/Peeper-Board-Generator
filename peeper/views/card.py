"""Reusable user card image handling and text wrapping."""

import logging
import tempfile
from pathlib import Path

import pixie

from peeper.config import Config
from peeper.errors import PeeperError
from peeper.models import UserCardInfo
from peeper.utils import fetch_url
from peeper.views.base import RoundedRenderer, logo_image, mask_corners
from peeper.views.canvas import Canvas
from peeper.views.fonts import DEFAULT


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
    icon_size: int
    icon_fonts = DEFAULT
    icon_weight = "H"

    def __init__(self, config: Config, info: UserCardInfo, img_path: str = ""):
        super().__init__(config)
        self.info = info
        self.avatar = download_image(info.avatar_url)
        self.icon = download_image(info.logo_url)
        self.has_remote_icon = self.icon is not None
        if self.icon is None:
            font = self.icon_fonts.brush(self.icon_weight, self.icon_size)
            self.icon = logo_image(img_path, self.icon_size, font)

    @staticmethod
    def prepare_picture(
        image: pixie.Image, size: int, radius: float = 0, *, crop: bool = True
    ) -> pixie.Image:
        if crop:
            edge = min(image.width, image.height)
            image = image.sub_image(
                (image.width - edge) // 2, (image.height - edge) // 2, edge, edge
            )
        tile = image.resize(int(size), int(size))
        if radius:
            mask_corners(tile, radius)
        return tile

    @staticmethod
    def picture(c: Canvas, image: pixie.Image | None, x, y, size, radius=0):
        if image is None:
            return
        tile = CardView.prepare_picture(image, size, radius)
        c.image.draw(tile, pixie.translate(x, y))
