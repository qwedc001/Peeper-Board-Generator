"""在渲染前限制远程图片的下载耗时、并发、大小和解码像素数。"""

import logging
import os
from base64 import b64encode
from contextlib import closing
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic

import pycurl
import requests
from PIL import Image

from peeper.utils import default_headers

_IMAGE_LIMIT = 8 * 1024 * 1024
_IMAGE_TIMEOUT = 10
_PIXEL_LIMIT = 4 * 1024 * 1024


def _init_slots() -> None:
    global _IMAGE_SLOTS
    _IMAGE_SLOTS = BoundedSemaphore(2)


_init_slots()
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_init_slots)


def _fetch_image(url: str, deadline: float) -> BytesIO:
    output = BytesIO()

    def write(chunk):
        if output.tell() + len(chunk) > _IMAGE_LIMIT:
            return 0
        return output.write(chunk)

    with closing(pycurl.Curl()) as request:
        request.setopt(pycurl.URL, requests.Request("GET", url).prepare().url)
        request.setopt(pycurl.USERAGENT, default_headers["User-Agent"])
        protocols = pycurl.PROTO_HTTP | pycurl.PROTO_HTTPS
        request.setopt(pycurl.PROTOCOLS, protocols)
        request.setopt(pycurl.REDIR_PROTOCOLS, protocols)
        request.setopt(pycurl.FOLLOWLOCATION, True)
        request.setopt(pycurl.MAXREDIRS, 10)
        request.setopt(pycurl.MAXFILESIZE, _IMAGE_LIMIT)
        request.setopt(pycurl.WRITEFUNCTION, write)
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            raise TimeoutError
        request.setopt(pycurl.TIMEOUT_MS, remaining)
        request.perform()
        if request.getinfo(pycurl.RESPONSE_CODE) != 200:
            raise ValueError("图片请求失败")
    return output


def _thumbnail(source) -> str:
    with Image.open(source, formats=("PNG", "JPEG", "WEBP", "GIF", "BMP")) as image:
        if image.width * image.height > _PIXEL_LIMIT:
            raise ValueError("图片像素过多")
        image.thumbnail((512, 512))
        output = BytesIO()
        image.convert("RGBA").save(output, format="PNG")
        return "data:image/png;base64," + b64encode(output.getbuffer()).decode("ascii")


def download_image(url: str) -> str | None:
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        deadline = monotonic() + _IMAGE_TIMEOUT
        if not _IMAGE_SLOTS.acquire(timeout=max(0, deadline - monotonic())):
            raise TimeoutError
        try:
            with _fetch_image(url, deadline) as source:
                return _thumbnail(source)
        finally:
            _IMAGE_SLOTS.release()
    except (OSError, pycurl.error, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        logging.getLogger(__name__).warning("加载名片图片失败 (%s)", type(exc).__name__)
        return None


def local_logo(path: str) -> str | None:
    if not path or not Path(path).is_file():
        return None
    try:
        return _thumbnail(path)
    except (OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        logging.getLogger(__name__).warning("站点标志无效，使用默认标志")
        return None
