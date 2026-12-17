import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

import app
from review import search, srt
from video_view import preview_filter


class Checks(unittest.TestCase):
    def test_tabs(self):
        qt = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            old = app.DATA, app.DICT
            try:
                app.DATA = Path(folder)
                app.DICT = app.DATA / "keywords.json"
                w = app.Window()
                self.assertEqual(
                    [w.tabs.tabText(i) for i in range(4)],
                    ["候選片段", "關鍵字與提示詞", "逐字稿校對", "批次清單"],
                )
                w.rows = [dict(a=9, b=12, text="紅色")]
                w.total = 70
                w.refresh()
                w.listrows()
                w.locate()
                self.assertEqual(w.tabs.currentIndex(), 2)
                self.assertEqual(w.edit.toPlainText(), "紅色")
                w.close()
                qt.processEvents()
            finally:
                app.DATA, app.DICT = old

    def test_merge(self):
        rows = [dict(a=5, b=8, text="紅色"), dict(a=15, b=17, text="藍色")]
        groups = search(
            rows, app.load(app.ROOT / "defaults.json"), "cut", True, True, 100
        )
        self.assertEqual([(g["a"], g["b"]) for g in groups], [(0, 45)])
        self.assertIn("00:00:05,000 --> 00:00:08,000", srt(rows))

    def test_video(self):
        self.assertIn("bwdif", preview_filter(("tt", 29.97, 1080)))
        self.assertEqual(preview_filter(("progressive", 29.97, 1080)), "scale=-2:720")


if __name__ == "__main__":
    unittest.main()
