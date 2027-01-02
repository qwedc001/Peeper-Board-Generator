from urllib.parse import urljoin, urlsplit

import requests

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError

default_headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

# 显式只接受 json 返回, 对 Hydro 有效
json_headers = {
    'Accept': 'application/json',
}


def _origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise PeeperError(ErrorCode.NETWORK, "平台请求地址无效")
    port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
    return parts.scheme, parts.hostname, port


def fetch_url(url: str, method: str = 'post', headers: dict | None = None,
              accept_codes: list[int] | None = None,
              timeout: float | tuple[float, float] = (5, 15),
              session: requests.Session | None = None,
              allow_redirect: bool = False, **kwargs) -> requests.Response:
    if accept_codes is None:
        accept_codes = [200]
    method = method.lower()
    if method not in ('post', 'get'):
        raise ValueError("不支持除 'post' 和 'get' 以外的其他连接方法")
    try:
        current_headers = default_headers.copy()
        if headers is not None:
            current_headers.update(headers)
        env = session if session is not None else requests
        # requests 默认在 307/308 之后重发完整表单。只有登录允许同源跳转。
        for hop in range(6):
            send = env.post if method == "post" else env.get
            response = send(url, headers=current_headers, timeout=timeout, allow_redirects=False, **kwargs)
            if not allow_redirect or not response.is_redirect:
                break
            response.close()
            if hop == 5:
                raise PeeperError(ErrorCode.NETWORK, "平台重定向次数过多")
            target = urljoin(url, response.headers["Location"])
            # 用请求库实际发送的规范化地址校验来源，防止两种 URL 解析方式不一致。
            target = requests.Request("GET", target).prepare().url
            if _origin(target) != _origin(url):
                raise PeeperError(ErrorCode.NETWORK, "拒绝跨站点重定向")
            url = target
            if response.status_code in (301, 302, 303):
                method = "get"
                kwargs.pop("data", None)
                kwargs.pop("json", None)
    except requests.Timeout as exc:
        raise PeeperError(ErrorCode.TIMEOUT, "平台请求超时") from exc
    except requests.exceptions.RequestException as e:
        raise PeeperError(ErrorCode.NETWORK, "无法连接到平台") from e
    code = response.status_code
    if code not in accept_codes:
        if kwargs.get("stream"):
            response.close()
        kind = ErrorCode.AUTH if code in (401, 403) else ErrorCode.NETWORK
        raise PeeperError(kind, f"平台返回 HTTP {code}")
    return response


def get_site_icon_url(config: Config) -> str:
    return urljoin(config.get_config()["url"], "/favicon-96x96.png")
