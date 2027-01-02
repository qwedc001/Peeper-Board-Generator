"""编辑范围限制在工作区已有的主题文件。浏览器草稿只覆盖本次渲染。"""

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

# Studio 属于源码仓库，不能通过已安装的 peeper 寻找可写目录。
SOURCE_THEMES = Path(__file__).resolve().parents[1] / "src" / "peeper" / "themes"


class ConflictError(ValueError):
    """本地文件比编辑器打开的版本更新。"""


class Workspace:
    def __init__(self, root: Path = SOURCE_THEMES):
        self.root = root.resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"找不到主题工作区 {self.root}，请用 --workspace 指定主题根目录")
        self.lock = Lock()

    def _paths(self) -> dict[str, Path]:
        files = {}
        for path in self.root.rglob("*"):
            relative = path.relative_to(self.root)
            if path.suffix not in (".html", ".css", ".svg") or len(relative.parts) < 2:
                continue
            if any(part.startswith((".", "_")) for part in relative.parts):
                continue
            if path.is_file() and path.resolve() == path:
                files[relative.as_posix()] = path
        return files

    def snapshot(self) -> tuple[str, dict[str, str]]:
        files = {}
        digest = hashlib.sha256()
        for name, path in sorted(self._paths().items()):
            text = path.read_text(encoding="utf-8")
            files[name] = text
            digest.update(f"{name}\0{text}\0".encode())
        return digest.hexdigest(), files

    def save(self, name: str, original: str, content: str) -> None:
        if not isinstance(content, str) or "\0" in content:
            raise ValueError("请保存文本内容")
        with self.lock:
            path = self._paths().get(name)
            if not path:
                raise ValueError("只能保存已有的模板和样式文件")
            raw = path.read_bytes()
            if raw.decode().replace("\r\n", "\n") != original:
                raise ConflictError(f"{name} 已在磁盘上修改，请先对照新版本")
            newline = "\r\n" if b"\r\n" in raw else "\n"
            with TemporaryDirectory(dir=path.parent, prefix=".studio-") as directory:
                temp = Path(directory) / path.name
                temp.write_bytes(content.replace("\r\n", "\n").replace("\n", newline).encode())
                temp.chmod(path.stat().st_mode)
                if path.is_symlink() or path.read_bytes() != raw:
                    raise ConflictError(f"{name} 已在磁盘上修改")
                os.replace(temp, path)
