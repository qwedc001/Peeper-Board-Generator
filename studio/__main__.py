"""python -m studio [--port 8765]，仅在本机提供编辑器。"""

import argparse
import json
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jinja2 import TemplateSyntaxError

from peeper.models.base.verdict import ALIAS_MAP
from peeper.themes.misc.palette import gradients

from .preview import preview, theme_entries
from .samples import presets
from .workspace import SOURCE_THEMES, ConflictError, Workspace

STATIC = Path(__file__).with_name("static")
TYPES = {".css": "text/css", ".html": "text/html", ".js": "text/javascript"}
ASSETS = {f"/{p.name}": p for p in STATIC.iterdir() if p.is_file() and p.suffix in TYPES}
MAX_BODY = 2 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # 轮询没有变化时也会有请求，避免刷屏。
        if int(code) >= 400:
            super().log_request(code, size)

    def _send(self, data, mime="application/json", status=200, *, png=None):
        if mime == "application/json":
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data) + len(png or b"")))
        if png is not None:
            self.send_header("X-Layout-Bytes", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(data)
            if png is not None:
                self.wfile.write(png)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self._send({"error": "请使用终端显示的本机地址"}, status=403)
        path = "/index.html" if self.path == "/" else self.path
        if path in ASSETS:
            file = ASSETS[path]
            return self._send(file.read_bytes(), TYPES[file.suffix] + "; charset=utf-8")
        self._send({"error": "未找到文件"}, status=404)

    def do_POST(self):
        # 只接受编辑器页面发起的同源 JSON 请求，防止外站表单和异源脚本修改工作区。
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != f"http://{self.server.host}"
            or self.headers.get_content_type() != "application/json"
        ):
            return self._send({"error": "仅接受本机编辑器的请求"}, status=403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self._send({"error": "请求应在 2 MiB 以内"}, status=413)
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise TypeError("请提交 JSON 对象")
            self._dispatch(body)
        except ConflictError as exc:
            self._send({"error": str(exc)}, status=409)
        except Exception as exc:  # noqa: BLE001  如实报告模板编译、求值及渲染错误。
            # 草稿尚未写完时保留上次画面，只给出出错文件和行号。
            error = f"缺少字段 {exc}" if isinstance(exc, KeyError) else str(exc)
            if isinstance(exc, TemplateSyntaxError):
                error = f"{exc.name} 第 {exc.lineno} 行 · {exc.message}"
            else:
                for frame in reversed(traceback.extract_tb(exc.__traceback__)):
                    if frame.filename.endswith((".html", ".css", ".svg")):
                        error = f"{frame.filename} 第 {frame.lineno} 行 · {error}"
                        break
            self._send({"error": error or type(exc).__name__}, status=400)

    def _dispatch(self, body):
        workspace = self.server.workspace
        if self.path == "/save":
            workspace.save(body["name"], body["original"], body["content"])
            return self._send({"saved": body["name"]})
        revision, files = workspace.snapshot()
        if self.path == "/workspace":
            if body.get("revision") == revision:
                return self._send({"revision": revision})
            return self._send(
                {
                    "revision": revision,
                    "files": files,
                    "entries": theme_entries(files),
                    "gradients": [group.name for group in gradients()],
                    "samples": presets(),
                    "verdicts": list(ALIAS_MAP),
                }
            )
        if self.path == "/preview":
            # 同一次请求返回 UTF-8 布局信息和原始 PNG，不给长榜做 base64 转码。
            result = preview(files, body["theme"], body["data"], body["drafts"])
            png = result.pop("png")
            layout = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
            return self._send(layout, "application/octet-stream", png=png)
        self._send({"error": "未知操作"}, status=404)


class StudioServer(ThreadingHTTPServer):
    def __init__(self, port: int, workspace: Workspace):
        super().__init__(("127.0.0.1", port), Handler)
        self.host = "127.0.0.1" if self.server_port == 80 else f"127.0.0.1:{self.server_port}"
        self.workspace = workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="本机端口，传 0 自动选择空闲端口")
    parser.add_argument("--workspace", type=Path, default=SOURCE_THEMES, help="包含各主题子目录的工作区")
    args = parser.parse_args()
    try:
        workspace = Workspace(args.workspace)
    except OSError as exc:
        parser.error(str(exc))
    try:
        server = StudioServer(args.port, workspace)
    except OSError as exc:
        parser.error(f"{exc}，可用 --port 0 选择空闲端口")
    with server:
        print(f"打开 http://{server.host}/ 预览主题，按 Ctrl+C 退出。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
