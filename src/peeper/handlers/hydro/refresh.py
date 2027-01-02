"""Hydro refresh protocol. All state transitions occur under the instance lock."""

import re
import time
from datetime import date, datetime
from urllib.parse import urlsplit

from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.utils.http import fetch_url
from peeper.utils.lock import timeout_seconds

from .client import auth_headers
from .errors import HydroErrorCode
from .verdict import VERDICT_MAP

SCRIPTS = ("problemStat", "rp")
_PENDING = {VERDICT_MAP[name] for name in ("Waiting", "Running", "Compiling", "Fetched")}


def validate_scripts(scripts):
    scripts = tuple(scripts)
    if any(script not in SCRIPTS for script in scripts):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "不支持的 Hydro 刷新脚本")
    return scripts


def site_url(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None
        or parts.query or parts.fragment or "\\" in url
    ):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "Hydro 地址应为不带凭据、查询串或片段的站点 URL")
    host = parts.netloc.lower()
    if parts.scheme == "https":
        host = host.removesuffix(":443")
    elif parts.scheme == "http":
        host = host.removesuffix(":80")
    path = re.sub(r"/d/[^/]+$", "", parts.path.rstrip("/"))
    return f"{parts.scheme}://{host}{path}"


def _unknown():
    return PeeperError(
        ErrorCode.SOURCE, "无法确认刷新是否已提交，请核查 Hydro 任务记录", HydroErrorCode.REFRESH_UNKNOWN
    )


def _undated():
    return PeeperError(
        ErrorCode.SOURCE, "刷新已成功，无法确认完成日，请核查 Hydro 任务时间", HydroErrorCode.REFRESH_UNKNOWN
    )


def _validate_state(state):
    if not isinstance(state, dict):
        raise TypeError("刷新记录格式错误")
    if set(state) - set(SCRIPTS):
        raise ValueError("未知的刷新任务")
    for key in SCRIPTS:
        if key not in state:
            continue
        entry = state[key]
        if not isinstance(entry, dict):
            raise TypeError("刷新任务格式错误")
        if set(entry) - {"record_id", "started_at", "status", "completed_at", "observed_at", "source_url", "verdict"}:
            raise ValueError("刷新记录含未知字段")
        if "source_url" in entry:
            site_url(entry["source_url"])
        if entry.get("status") in ("running", "undated"):
            rid = entry.get("record_id")
            if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
                raise ValueError("刷新任务 ID 无效")
        required = {"completed": "completed_at", "undated": "observed_at"}.get(entry.get("status"))
        for key in ("completed_at", "started_at", "observed_at"):
            if key == required or key in entry:
                if type(entry[key]) not in (int, float):
                    raise ValueError("刷新时间格式错误")
                date.fromtimestamp(entry[key])


def _completion_time(record, entry, observed_at: float) -> float | None:
    # A resumed task may have completed before midnight. Never date it by the GET.
    started = entry.get("started_at")
    stamp = record.get("judgeAt")
    if isinstance(stamp, str):
        try:
            finished = datetime.fromisoformat(stamp)
            if finished.tzinfo is not None:
                # 只按业务日判断，允许服务器与本地时钟在同一天内存在小幅偏差。
                day = date.fromtimestamp(finished.timestamp())
                if day > date.fromtimestamp(observed_at) or (started is not None and day < date.fromtimestamp(started)):
                    return None
                return finished.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    # 只有发起和观测成功都在同一业务日，才能在缺少 judgeAt 时确定完成日。
    if started is not None and date.fromtimestamp(started) == date.fromtimestamp(observed_at):
        return started
    return None


class HydroRefresh:
    def __init__(self, handler):
        self.config = handler.config
        self.url = handler.url
        self.key = handler.instance_key
        self.timeout = timeout_seconds(self.config.get_config().get("refresh_timeout", 300))

    def _load(self):
        with wrap_errors(ErrorCode.CACHE_IO, "读取刷新记录失败"):
            state = self.config.storage.read_state(self.key)
            if state is None:
                return {}
            _validate_state(state)
            return state

    def _save(self, state):
        self.config.storage.write_state(self.key, state)

    def _submit(self, script, state):
        headers = auth_headers(self.config)
        payload = {"id": script, "args": ""}
        # A crash after POST but before receiving rid must not cause a second POST.
        state[script] = {"status": "unknown", "started_at": time.time(), "source_url": self.url}
        self._save(state)
        for attempt in range(2):
            try:
                response = fetch_url(self.url + "manage/script", headers=headers, json=payload).json()
                rid = response.get("rid")
                sudo = "user/sudo" in (response.get("url") or "")
            except Exception as exc:
                if isinstance(exc, PeeperError) and exc.code == ErrorCode.AUTH:
                    state[script]["status"] = "failed"
                    self._save(state)
                    raise
                raise _unknown() from exc
            if rid:
                if type(rid) not in (str, int) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(rid)):
                    raise _unknown()
                state[script].update(status="running", record_id=str(rid))
                self._save(state)
                return
            if not sudo:
                raise _unknown()
            # An explicit sudo challenge means the script was not started.
            state[script]["status"] = "failed"
            self._save(state)
            if attempt:
                raise PeeperError(ErrorCode.AUTH, "Hydro sudo 验证失败", HydroErrorCode.SUDO_FAILED)
            try:
                fetch_url(
                    self.url + "user/sudo",
                    headers=headers,
                    data={"password": self.config.get_config()["credentials"]["password"]},
                )
            except Exception as exc:
                raise PeeperError(ErrorCode.AUTH, "Hydro sudo 验证失败", HydroErrorCode.SUDO_FAILED) from exc
            state[script]["status"] = "unknown"
            self._save(state)

    def _poll(self, script, state):
        entry = state[script]
        # Record IDs are domain-scoped. An instance_id may also group distinct
        # origins, so never forward a session to an arbitrary persisted URL.
        source = entry.get("source_url")
        if not isinstance(source, str) or site_url(source) != site_url(self.url):
            raise PeeperError(
                ErrorCode.SOURCE, "请从提交任务的原站点恢复刷新", HydroErrorCode.REFRESH_UNKNOWN
            )
        url = source.rstrip("/") + "/record/" + entry["record_id"]
        headers = auth_headers(self.config)
        deadline = time.monotonic() + self.timeout
        while True:
            response = fetch_url(url, method="get", headers=headers)
            try:
                record = response.json()["rdoc"]
                status = record["status"]
            except (KeyError, ValueError, TypeError) as exc:
                raise _unknown() from exc
            if type(status) is not int:
                raise _unknown()
            if status == VERDICT_MAP["Accepted"]:
                observed_at = time.time()
                completed_at = _completion_time(record, entry, observed_at)
                if completed_at is None:
                    # 已知任务最晚在此刻完成。等到下一业务日就能安全发起新一轮。
                    entry.update(status="undated", observed_at=observed_at)
                    self._save(state)
                    raise _undated()
                entry.update(status="completed", completed_at=completed_at)
                self._save(state)
                return
            if status not in _PENDING:
                if status not in VERDICT_MAP.values():
                    raise _unknown()
                entry.update(status="failed", verdict=status)
                self._save(state)
                raise PeeperError(ErrorCode.SOURCE, f"Hydro {script} 刷新失败", HydroErrorCode.REFRESH_FAILED)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PeeperError(
                    ErrorCode.TIMEOUT, f"等待 {script} 超时，保留远端任务", HydroErrorCode.REFRESH_TIMEOUT
                )
            time.sleep(min(1, remaining))

    def ensure_locked(self, scripts=SCRIPTS) -> str:
        """Caller holds the instance lock through ranking capture and publication."""
        scripts = validate_scripts(scripts)
        state = self._load()
        # Resume outstanding work first, even across midnight or a different script request.
        for script in SCRIPTS:
            status = state.get(script, {}).get("status")
            if status == "running":
                self._poll(script, state)
            elif status == "undated":
                if date.fromtimestamp(state[script]["observed_at"]) >= date.today():
                    raise _undated()
            elif script in state and status not in ("completed", "failed"):
                raise _unknown()
        for script in scripts:
            entry = state.get(script, {})
            if (
                entry.get("status") == "completed"
                and date.fromtimestamp(entry["completed_at"]) == date.today()
            ):
                continue
            self._submit(script, state)
            self._poll(script, state)
        # 用提交批次关联各域读取的排名，不把脚本结束时间当作排名的数据截止点。
        return "|".join(
            f"{name}:{state[name].get('record_id', '')}:{state[name]['completed_at']}"
            for name in scripts
        )
