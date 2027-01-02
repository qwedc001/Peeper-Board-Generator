"""Run with an isolated Python interpreter after installing the wheel, outside the checkout."""

import json
import os
import sys
from datetime import date
from importlib.metadata import version
from pathlib import Path
from subprocess import check_output
from zipfile import ZipFile

import peeper
from peeper.constants import VERSION_INFO
from peeper.models import DailyJson, UserCardInfo
from peeper.themes import THEMES

assert Path(peeper.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert not list(Path.cwd().iterdir())
assert not os.access(Path.cwd(), os.W_OK)
assert not os.access(Path(peeper.__file__).parent, os.W_OK)
with ZipFile(sys.argv[1]) as archive:
    files = archive.namelist()
    for number in (1, 2):
        schema = json.loads(archive.read(f"peeper/storage/schemas/board-v{number}.schema.json"))
        assert schema["properties"]["version"]["const"] == number
    assert len([p for p in files if p.endswith((".otf", ".ttf"))]) == 8
    assert len([p for p in files if p.startswith("peeper/") and p.endswith("OFL.txt")]) == 3
    assert all(p.startswith(("peeper/", "peeper_board_generator-")) for p in files)
    assert not any(p.endswith(("config.json", ".log", ".pyc")) for p in files)

assert VERSION_INFO == "v" + version("peeper-board-generator")
for command in ([sys.executable, "-I", "-m", "peeper"], [str(Path(sys.executable).with_name("peeper"))]):
    assert VERSION_INFO in check_output([*command, "--version"], text=True)
    assert "--filestore" in check_output([*command, "--help"], text=True)

migration = Path(sys.executable).with_name("peeper-migrate")
assert "--dry-run" in check_output([str(migration), "--help"], text=True)

client = peeper.Peeper({"board_name": "Test", "remote_images": False})
assert set(THEMES) == {"horizon", "misc", "garden", "press"}
for name in THEMES:
    board = client.render_daily(DailyJson(submissions=[], rankings=[]), target=date.today(), theme=name)
    card = client.render_user_card(UserCardInfo(platform_name="Test", handle="Alice"), theme=name)
    assert all(result.data.startswith(b"\x89PNG") for result in (board, card))
assert not list(Path.cwd().iterdir())
