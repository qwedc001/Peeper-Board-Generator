"""在渲染前限制远程图片的下载耗时、并发、大小和解码像素数。"""

import logging
import os
import re
from base64 import b64encode
from contextlib import closing
from io import BytesIO
from math import ceil, isfinite
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic
from typing import BinaryIO

import pycurl
import requests
from lxml import etree
from PIL import Image, UnidentifiedImageError
from takumi_py import TakumiError

from peeper.errors import ErrorCode, PeeperError
from peeper.utils import default_headers

from . import worker

_IMAGE_LIMIT = 8 * 1024 * 1024
_IMAGE_TIMEOUT = 10
_PIXEL_LIMIT = 4 * 1024 * 1024
_SVG_UNITS = {"px": 1, "pt": 96 / 72, "pc": 16, "in": 96, "cm": 96 / 2.54, "mm": 96 / 25.4, "q": 96 / 101.6}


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


def _svg_size(root: etree._Element) -> tuple[int, int]:
    """按 96 dpi 换算绝对尺寸，只有一边确定时由 viewBox 的宽高比推算另一边。"""

    def dimension(name: str) -> float | None:
        raw = root.get(name, "").strip().lower()
        if not raw or raw == "auto" or raw.endswith(("%", "em", "ex")):
            return None
        for unit, scale in _SVG_UNITS.items():
            if raw.endswith(unit):
                return float(raw.removesuffix(unit)) * scale
        return float(raw)

    width, height = dimension("width"), dimension("height")
    if width is None or height is None:
        _, _, w, h = map(float, re.split(r"[\s,]+", root.get("viewBox", "").strip()))
        if not (isfinite(w) and isfinite(h) and w > 0 and h > 0):
            raise ValueError("SVG viewBox 无效")
        if width is None and height is None:
            width, height = w, h
        elif width is None:
            width = height * w / h
        else:
            height = width * h / w
    if not (0 < width <= _PIXEL_LIMIT and 0 < height <= _PIXEL_LIMIT):
        raise ValueError("SVG 尺寸无效")
    width, height = ceil(width), ceil(height)
    if width * height > _PIXEL_LIMIT:
        raise ValueError("图片像素过多")
    scale = min(1, 512 / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def _svg_thumbnail(data: bytes) -> Image.Image:
    """只接受自包含的静态 SVG。先检查原始尺寸，再用有界渲染队列生成缩略图。"""
    if len(data) > _IMAGE_LIMIT or not data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        raise ValueError("无效的 SVG")
    parser = etree.XMLParser(
        resolve_entities=False, load_dtd=False, no_network=True, remove_comments=True, remove_pis=True
    )
    root = etree.fromstring(data, parser)
    if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg") or root.getroottree().docinfo.doctype:
        raise ValueError("无效的 SVG 文档")
    has_text = False
    for node in root.iter():
        tag = etree.QName(node).localname
        if tag == "text":
            has_text = True
        if tag in {"script", "foreignObject", "image", "filter", "feImage"}:
            raise ValueError("不支持嵌入资源或脚本")
        for key, value in node.items():
            if etree.QName(key).localname == "href" and not value.strip().startswith("#"):
                raise ValueError("不支持外部引用")
        for value in (node.text or "", *node.attrib.values()):
            if re.search(r"""@import|url\s*\((?!\s*['"]?#)""", value, re.IGNORECASE):
                raise ValueError("不支持外部样式资源")

    width, height = _svg_size(root)
    svg = etree.tostring(root, encoding="utf-8")
    try:
        pixels = worker.run(lambda engine: engine.svg_pixels(svg, width, height, has_text=has_text))
    except (TakumiError, PeeperError) as exc:
        raise ValueError("SVG 栅格化失败") from exc
    if not any(pixels[3::4]):
        raise ValueError("SVG 没有可见内容")
    return Image.frombytes("RGBA", (width, height), pixels)


def _thumbnail(source: BinaryIO) -> str:
    try:
        image = Image.open(source, formats=("PNG", "JPEG", "WEBP", "GIF", "BMP", "PPM", "QOI"))
    except UnidentifiedImageError:
        source.seek(0)
        image = _svg_thumbnail(source.read(_IMAGE_LIMIT + 1))
    with image:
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


def local_logo(path: str | Path | None) -> str | None:
    if path is None:
        return None
    source = Path(path)
    if not source.is_file():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"Logo 文件不存在：{source}")
    try:
        with source.open("rb") as stream:
            return _thumbnail(stream)
    except (OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"Logo 文件无效：{source}") from exc
