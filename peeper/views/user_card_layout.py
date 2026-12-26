"""加载头像和站点图标，将名片数据绑定到 XML 的 UserCardView。"""

import logging
import tempfile
from contextlib import closing
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic

import pixie
import pycurl
from PIL import Image
from easy_pixie import Layout, template

from peeper.utils import default_headers

from . import RENDER_LOCK
from .logo import logo_image
from .providers.user_card_provider import UserCardProvider

_IMAGE_LIMIT = 8 * 1024 * 1024
_IMAGE_SLOTS = BoundedSemaphore(2)
_IMAGE_TIMEOUT = 10
_PIXEL_LIMIT = 4 * 1024 * 1024
_THUMBNAIL_SIZE = 512


def _fetch_image(url: str, path: Path, deadline: float) -> None:
    with path.open("wb") as output, closing(pycurl.Curl()) as request:
        def write(chunk):
            if output.tell() + len(chunk) > _IMAGE_LIMIT:
                return 0
            return output.write(chunk)

        request.setopt(pycurl.URL, url)
        request.setopt(pycurl.USERAGENT, default_headers["User-Agent"])
        request.setopt(pycurl.PROTOCOLS, pycurl.PROTO_HTTP | pycurl.PROTO_HTTPS)
        request.setopt(pycurl.REDIR_PROTOCOLS, pycurl.PROTO_HTTP | pycurl.PROTO_HTTPS)
        request.setopt(pycurl.FOLLOWLOCATION, True)
        request.setopt(pycurl.MAXREDIRS, 10)
        request.setopt(pycurl.MAXFILESIZE, _IMAGE_LIMIT)
        request.setopt(pycurl.WRITEFUNCTION, write)
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            raise TimeoutError
        request.setopt(pycurl.TIMEOUT_MS, remaining)
        try:
            request.perform()
        except pycurl.error as exc:
            if exc.args[0] == pycurl.E_OPERATION_TIMEDOUT:
                raise TimeoutError from exc
            raise
        if request.getinfo(pycurl.RESPONSE_CODE) != 200:
            raise ValueError("图片请求失败")


def _thumbnail(path: Path) -> None:
    # 只让 Pixie 读取尺寸受限、已重新编码的 PNG
    with Image.open(path, formats=("PNG", "JPEG", "WEBP", "GIF", "BMP")) as image:
        if image.width * image.height > _PIXEL_LIMIT:
            raise ValueError("图片像素过多")
        image.thumbnail((_THUMBNAIL_SIZE, _THUMBNAIL_SIZE))
        thumbnail = image.convert("RGBA")
    with thumbnail:
        thumbnail.save(path, format="PNG")


def download_image(url: str) -> pixie.Image | None:
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        deadline = monotonic() + _IMAGE_TIMEOUT
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image.png"
            if not _IMAGE_SLOTS.acquire(timeout=max(0, deadline - monotonic())):
                raise TimeoutError
            try:
                _fetch_image(url, path, deadline)
                _thumbnail(path)
            finally:
                _IMAGE_SLOTS.release()
            with RENDER_LOCK:
                return pixie.read_image(str(path))
    except (OSError, pycurl.error, Image.DecompressionBombError, pixie.PixieError, SyntaxError, ValueError) as exc:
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
