"""Fail during packaging if a checkout or sdist lacks required theme resources."""

from hashlib import sha256
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CheckAssets(BuildHookInterface):
    def initialize(self, version, build_data):
        fonts = Path(self.root) / "src/peeper/assets/fonts"
        for row in (fonts / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
            digest, name = row.split(maxsplit=1)
            path = fonts / name
            if not path.is_file():
                raise FileNotFoundError(f"缺少字体 {name}，请运行 git submodule update --init --recursive")
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"字体校验失败：{name}")
            if not (path.parent if path.parent.name != "ttf" else path.parent.parent).joinpath("OFL.txt").is_file():
                raise FileNotFoundError(f"缺少 {name} 的 OFL.txt")
