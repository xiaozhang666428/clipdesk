import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app import App, API_LABEL
from core import QUEUED, SKIPPED, Store


class DesktopTests(unittest.TestCase):
    def test_submission_without_window(self):
        # Exercise the actual form submission handler without an interactive desktop.
        with tempfile.TemporaryDirectory() as folder:
            app = App.__new__(App)
            app.store = Store(Path(folder))
            video = Path(folder) / "素材.mp4"
            video.write_bytes(b"fixture")
            app.video = MagicMock()
            app.video.get.return_value = str(video)
            app.selected = {name: MagicMock() for name in ("youtube", "xhs")}
            for flag in app.selected.values():
                flag.get.return_value = True
            app.common = MagicMock()
            app.common.read.return_value = dict(title="共用", body="一", tags="", cover="")
            (Path(folder) / "youtube-client.json").write_text("{}")
            app.settings = {"xhs": dict(account="笔记号", custom=True,
                                        data=dict(title="笔记", body="二", tags="三", cover=""))}
            app.tabs, app.jobs, app.refresh, app.start = MagicMock(), object(), MagicMock(), MagicMock()
            app.enqueue(True)
            xhs, youtube = [r["spec"] for r in app.store.rows()]
            self.assertEqual((youtube["mode"], youtube["title"]), ("api", "共用"))
            self.assertEqual((xhs["account"], xhs["title"], xhs["body"], xhs["tags"]),
                             ("笔记号", "笔记", "二", "三"))
            app.start.assert_called_once()

    def test_compose_batch_and_cancel(self):
        with tempfile.TemporaryDirectory() as folder:
            window = tk.Tk()
            try:
                store = Store(Path(folder))
                app = App(window, store)
                window.update_idletasks()
                video = Path(folder) / "短 片.mp4"
                video.write_bytes(b"offline fixture")
                app.video.set(str(video))
                app.common.values["title"].set("共用标题")
                app.common.body.insert("1.0", "共用文案")
                app.selected["douyin"].set(True)
                app.selected["youtube"].set(True)
                custom = dict(title="专用标题", body="专用文案", tags="标签", cover="")
                app.settings["youtube"] = dict(account="频道一", method=API_LABEL, custom=True, data=custom)
                with patch("app.messagebox.showerror") as error:
                    app.enqueue(False)
                    error.assert_called_once()
                self.assertEqual(store.rows(), [])
                (Path(folder) / "youtube-client.json").write_text("{}")
                app.enqueue(False)
                rows = store.rows()
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["spec"]["title"], "专用标题")
                self.assertEqual(rows[0]["spec"]["mode"], "api")
                self.assertEqual(rows[1]["spec"]["title"], "共用标题")
                self.assertEqual(rows[1]["state"], QUEUED)
                app.tree.selection_set(str(rows[0]["id"]))
                app.cancel()
                self.assertEqual(store.rows()[0]["state"], SKIPPED)
            finally:
                window.destroy()
