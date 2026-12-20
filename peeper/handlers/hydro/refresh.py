"""Hydro refresh protocol. All state transitions occur under the instance lock."""

import json
import re
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.utils.http import fetch_url
from peeper.utils.lock import timeout_seconds
from peeper.utils.storage import atomic_json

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


def _validate_state(state):
    if not isinstance(state, dict):
        raise TypeError("刷新记录格式错误")
    for key in SCRIPTS:
        if key not in state:
            continue
        entry = state[key]
        if not isinstance(entry, dict):
            raise TypeError("刷新任务格式错误")
        if entry.get("status") == "running":
            rid = entry.get("record_id")
            if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
                raise ValueError("刷新任务 ID 无效")
        if entry.get("status") == "completed":
            date.fromtimestamp(entry["completed_at"])
        if "started_at" in entry:
            date.fromtimestamp(entry["started_at"])


def _completion_time(record, entry):
    # A resumed task may have completed before midnight. Never date it by the GET.
    stamp = record.get("judgeAt")
    if isinstance(stamp, str):
        try:
            finished = datetime.fromisoformat(stamp)
            if finished.tzinfo is not None:
                return finished.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    # Without a server timestamp only a task started today can be reused today.
    # Old manually recovered entries may lack even a start time.
    return entry.get("started_at", 0)


class HydroRefresh:
    def __init__(self, handler):
        self.config = handler.config
        self.url = handler.url
        self.default_instance = handler.instance_id == site_url(self.url)
        self.root = Path(self.config.work_dir) / "data"
        self.path = self.root / ".refresh" / f"{handler.instance_key}.json"
        self.timeout = timeout_seconds(self.config.get_config().get("refresh_timeout", 300))

    def _load(self):
        with wrap_errors(ErrorCode.CACHE_IO, "读取刷新记录失败"):
            if self.path.exists():
                state = json.loads(self.path.read_text(encoding="utf-8"))
                _validate_state(state)
                return state
            # Legacy timestamps identify a site only, never a separately keyed instance.
            if not self.default_instance:
                return {}
            legacy = self.root / "reload_cache.json"
            if not legacy.exists():
                return {}
            timestamps = json.loads(legacy.read_text(encoding="utf-8"))
            state = {}
            for url, scripts in timestamps.items():
                if site_url(url) != site_url(self.url):
                    continue
                for script, stamp in scripts.items():
                    if script in SCRIPTS and (script not in state or stamp > state[script]["completed_at"]):
                        state[script] = {"status": "completed", "completed_at": stamp}
            _validate_state(state)

            if state:
                atomic_json(self.path, state)
            return state

    def _submit(self, script, state):
        headers = auth_headers(self.config)
        payload = {"id": script, "args": ""}
        # A crash after POST but before receiving rid must not cause a second POST.
        state[script] = {"status": "unknown", "started_at": time.time()}
        atomic_json(self.path, state)
        for attempt in range(2):
            try:
                response = fetch_url(self.url + "manage/script", headers=headers, json=payload).json()
                rid = response.get("rid")
                sudo = "user/sudo" in (response.get("url") or "")
            except Exception as exc:
                if isinstance(exc, PeeperError) and exc.code == ErrorCode.AUTH:
                    state[script]["status"] = "failed"
                    atomic_json(self.path, state)
                    raise
                raise _unknown() from exc
            if rid:
                if type(rid) not in (str, int) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(rid)):
                    raise _unknown()
                state[script].update(status="running", record_id=str(rid), source_url=self.url)
                atomic_json(self.path, state)
                return
            if not sudo:
                raise _unknown()
            # An explicit sudo challenge means the script was not started.
            state[script]["status"] = "failed"
            atomic_json(self.path, state)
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
            atomic_json(self.path, state)

    def _poll(self, script, state):
        entry = state[script]
        # Record IDs are domain-scoped. An instance_id may also group distinct
        # origins, so never forward a session to an arbitrary persisted URL.
        source = entry.get("source_url", self.url)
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
                entry.update(status="completed", completed_at=_completion_time(record, entry))
                atomic_json(self.path, state)
                return
            if status not in _PENDING:
                if status not in VERDICT_MAP.values():
                    raise _unknown()
                entry.update(status="failed", verdict=status)
                atomic_json(self.path, state)
                raise PeeperError(ErrorCode.SOURCE, f"Hydro {script} 刷新失败", HydroErrorCode.REFRESH_FAILED)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PeeperError(
                    ErrorCode.TIMEOUT, f"等待 {script} 超时，保留远端任务", HydroErrorCode.REFRESH_TIMEOUT
                )
            time.sleep(min(1, remaining))

    def ensure_locked(self, scripts=SCRIPTS):
        """Caller holds the instance lock through ranking capture and publication."""
        scripts = validate_scripts(scripts)
        state = self._load()
        # Resume outstanding work first, even across midnight or a different script request.
        for script in SCRIPTS:
            status = state.get(script, {}).get("status")
            if status == "running":
                self._poll(script, state)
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
