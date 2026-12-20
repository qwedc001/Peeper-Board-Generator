"""Hydro login and the shared JSON/HTML authentication headers."""
import requests

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError
from peeper.utils.http import fetch_url


def login(url: str, credentials: dict) -> requests.Session:
    session = requests.Session()
    try:
        fetch_url(f"{url}login", method="post", data=credentials,
                  session=session, allow_redirect=True)
    except Exception:
        session.close()
        raise
    return session


def auth_headers(config: Config, *, as_json: bool = True) -> dict[str, str]:
    session = config.get_config().get("session")
    if session is None or not {"sid", "sid.sig"} <= session.cookies.get_dict().keys():
        raise PeeperError(ErrorCode.AUTH, "登录信息无效，请重试")
    cookies = session.cookies.get_dict()
    headers = {"Cookie": f"sid={cookies['sid']};sid.sig={cookies['sid.sig']};"}
    if as_json:
        headers["Accept"] = "application/json"
    return headers
