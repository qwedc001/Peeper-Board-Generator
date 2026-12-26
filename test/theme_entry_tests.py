"""检查主题发现和单入口的默认回退。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from peeper.registry import THEMES, discover_themes, get_view


class ThemeEntryTests(TestCase):
    def test_only_view_declarations_register_theme_entries(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for name, body in {
            "board": '<View name="BoardView"><Spacer/></View>'
            '<Component name="UserCardView"><Text lineHeight="em" maxLines="1" id="local_parameter"/></Component>',
            "card": '<View name="UserCardView"><Spacer/></View>'
            '<Import name="BoardView" src="piece.xml"/>',
            "helpers": '<Component name="BoardView"><Spacer/></Component>',
        }.items():
            folder = root / name
            folder.mkdir()
            (folder / "piece.xml").write_text("<Spacer/>", encoding="utf-8")
            (folder / f"{name}.xml").write_text(f"<Views>{body}</Views>", encoding="utf-8")

        discovered = discover_themes(root)
        self.assertEqual(set(discovered), {"board", "card"})
        self.assertEqual(set(discovered["board"]), {"daily", "rank"})
        self.assertEqual(set(discovered["card"]), {"user"})
        with patch.dict(THEMES, discovered):
            self.assertIs(get_view("board", "user"), get_view("misc", "user"))
            for mode in ("daily", "rank"):
                self.assertIs(get_view("card", mode), get_view("misc", mode))
