import logging
from urllib.parse import urljoin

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
        if method == 'post':
            response = env.post(url, headers=current_headers, timeout=timeout, **kwargs)
        else:
            response = env.get(url, headers=current_headers, timeout=timeout, **kwargs)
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
    if not allow_redirect and response.history:
        # 检查是否因为权限等问题被重定向到登录页之类的，因为 response.status_code 为最终 URL 的状态码
        logging.warning(f"访问 {url} 时被重定向 {len(response.history)} 次，最终 URL 为 {response.url}")
    return response


def get_site_icon_url(config: Config) -> str:
    return urljoin(config.get_config()["url"], "/favicon-96x96.png")
