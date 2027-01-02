"""Stamp a disposable checkout before building a PyPI development release."""

import os
import tomllib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sha = os.environ["GITHUB_SHA"]
now = datetime.now(ZoneInfo("Asia/Shanghai"))
label = f"dev-{now:%Y%m%d}-{sha[:7]}"
url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/commit/{sha}"
project = Path("pyproject.toml")
constants = Path("src/peeper/constants.py")
metadata = project.read_text()
base = tomllib.loads(metadata)["project"]["version"]
version = f"{base}.dev{now:%Y%m%d%H%M}"
command = "pip install peeper-board-generator"
title = "# Peeper Board Generator"
metadata = metadata.replace(f'version = "{base}"', f'version = "{version}"', 1)
metadata = metadata.replace(title, f"{title}\n\n**Nightly · [{label}]({url})**", 1)
metadata = metadata.replace(command, f"{command}=={version}", 1)
info = tomllib.loads(metadata)["project"]
if info["version"] != version or label not in info["readme"]["text"]:
    raise ValueError("Nightly metadata is incomplete")
source = constants.read_text()
if f'VERSION_INFO = "v{base}"' not in source:
    raise ValueError("CLI version differs from pyproject.toml")
constants.write_text(source.replace(f'"v{base}"', f'"v{version}"', 1))
project.write_text(metadata)
print(version, label)
