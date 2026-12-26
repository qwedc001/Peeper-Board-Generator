"""加载头像和站点图标，将名片数据绑定到 XML 的 UserCardView。"""

import logging
import tempfile
from pathlib import Path
from threading import BoundedSemaphore

import pixie
from easy_pixie import Layout, template

from peeper.errors import PeeperError
from peeper.utils import fetch_url

from . import RENDER_LOCK
from .logo import logo_image
from .providers.user_card_provider import UserCardProvider

_IMAGE_LIMIT = 8 * 1024 * 1024
_IMAGE_SLOTS = BoundedSemaphore(2)


def download_image(url: str) -> pixie.Image | None:
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        with _IMAGE_SLOTS, tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image.png"
            with fetch_url(url, method="get", stream=True) as response, path.open("wb") as output:
                if int(response.headers.get("Content-Length", 0)) > _IMAGE_LIMIT:
                    raise ValueError("图片过大")
                for chunk in response.iter_content(64 * 1024):
                    if output.tell() + len(chunk) > _IMAGE_LIMIT:
                        raise ValueError("图片过大")
                    output.write(chunk)
            with RENDER_LOCK:
                return pixie.read_image(str(path))
    except (OSError, PeeperError, pixie.PixieError, ValueError) as exc:
        logging.getLogger(__name__).warning("加载名片图片失败 (%s)", type(exc).__name__)
        return None


class UserCardLayout(Layout):
    entry = "UserCardView"
    width_key = "width"

    def __init__(self, path, config, info, img_path=""):
        views = template(path)
        super().__init__(views, UserCardProvider(info, views.resources))
        self.img_path = img_path
        self._images = None

    def preload(self):
        """在绘制前获取资源，避免等待网络时阻塞其他渲染。"""
        info = self.provider.info
        self._images = download_image(info.avatar_url), download_image(info.logo_url)

    load_images = preload

    def prepare(self, data: dict) -> None:
        if self._images is None:
            self.preload()
        avatar, icon = self._images
        self._images = None
        if icon is None:
            props = self.views.resources
            size = int(props.get("dimen.icon", 44))
            font = self.views.fonts.brush(props.get("string.iconWeight", "H"), size)
            icon = logo_image(self.img_path, size, font)
        data.update(avatar=avatar, icon=icon)
