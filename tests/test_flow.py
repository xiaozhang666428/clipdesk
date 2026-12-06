import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core import (ACTIVE, CHECK, FAILED, MANUAL, PRIVATE, QUEUED, SKIPPED, WAITING,
                  Store, hashtags, profile_path)
from adapters import PLATFORMS, allowed, draft_body
from runner import Job
import youtube_api


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.video = self.root / "素材 1.mp4"
        self.video.write_bytes(b"fixture")
        self.store = Store(self.root)
        self.spec = dict(platform="youtube", account="A", title="标题", body="正文",
                         tags="#话题,另一个 #话题", cover="", video=str(self.video), mode="api")
        self.store.add([self.spec])
        self.row = self.store.rows()[0]

    def test_atomic_batch(self):
        with self.assertRaises(TypeError):
            self.store.add([self.spec, {"broken": {0}}])
        self.assertEqual(len(self.store.rows()), 1)

    def test_recover(self):
        self.store.add([dict(self.spec, account="B")])
        self.store.move(self.row["id"], QUEUED, ACTIVE)
        self.store.move(self.row["id"], ACTIVE, WAITING)
        self.store.recover()
        new, old = self.store.rows()
        self.assertEqual([new["state"], old["state"]], [QUEUED, CHECK])
        self.store.retry(old, web=True)
        with self.assertRaises(ValueError):
            self.store.retry(old)
        self.assertEqual(self.store.rows()[1]["spec"]["mode"], "web")

    def test_missing_source(self):
        self.video.unlink()
        Job(self.store, self.row, None).run()
        self.assertEqual(self.store.rows()[0]["state"], FAILED)

    @patch.object(Job, "youtube")
    def test_cancellation_before_worker_claim(self, upload):
        self.store.move(self.row["id"], QUEUED, SKIPPED)
        Job(self.store, self.row, None).run()
        upload.assert_not_called()
        self.assertEqual(self.store.rows()[0]["state"], SKIPPED)
        self.assertEqual(len(self.store.history(self.row["id"])), 2)

    def test_accounts(self):
        ids = [profile_path(self.root, k, a) for k in PLATFORMS for a in ("a", "A", "../测试")]
        self.assertEqual(len(set(ids)), 21)
        self.assertTrue(all(p.is_relative_to(self.root / "profiles") for p in ids))

    def test_origins(self):
        xhs = PLATFORMS["xhs"]
        self.assertTrue(allowed(xhs.url, xhs))
        for url in ["http://creator.xiaohongshu.com/publish/publish",
                    "https://creator.xiaohongshu.com.example.org/publish/publish",
                    "https://creator.xiaohongshu.com/login",
                    "https://creator.xiaohongshu.com/publish/publish-else"]:
            self.assertFalse(allowed(url, xhs))

    def test_captions(self):
        self.assertEqual(hashtags(self.spec["tags"]), ["话题", "另一个"])
        self.assertTrue(draft_body(self.spec, PLATFORMS["tiktok"]).startswith("标题\n正文"))

    @patch("youtube_api.upload")
    @patch("youtube_api.connect", return_value=(object(), "Demo", "UC123"))
    def test_oauth_cancel(self, connect, upload):
        Job(self.store, self.row, lambda *args: "later").run()
        upload.assert_not_called()
        self.assertEqual(self.store.rows()[0]["state"], CHECK)

    @patch("youtube_api.connect", return_value=(object(), "Demo", "UC123"))
    @patch("youtube_api.upload", side_effect=TimeoutError("SECRET"))
    def test_unknown_upload(self, upload, connect):
        Job(self.store, self.row, lambda *args: "upload").run()
        self.assertEqual(self.store.rows()[0]["state"], CHECK)
        self.assertNotIn("SECRET", str(self.store.history(1)))

    @patch("youtube_api.connect", return_value=(object(), "Demo", "UC123"))
    @patch("youtube_api.upload", return_value="VIDEO_ID")
    @patch("youtube_api.set_cover", side_effect=ValueError)
    def test_receipt_survives_cover_error(self, cover, upload, connect):
        image = self.root / "cover.jpg"
        image.write_bytes(b"test")
        self.row["spec"]["cover"] = str(image)
        Job(self.store, self.row, lambda *args: "upload").run()
        row = self.store.rows()[0]
        self.assertEqual((row["state"], row["receipt"]), (PRIVATE, "VIDEO_ID"))
        with self.assertRaises(ValueError):
            self.store.retry(row)
        self.assertIn("封面设置失败", str(self.store.history(1)))

    def test_sdk_request(self):
        from googleapiclient.http import MediaFileUpload
        service = MagicMock()
        insert = service.videos.return_value.insert
        insert.return_value.next_chunk.side_effect = [(MagicMock(progress=lambda: 0.5), None),
                                                      (None, {"id": "receipt"})]
        progress = []
        self.assertEqual(youtube_api.upload(service, self.spec, progress.append), "receipt")
        params = insert.call_args.kwargs
        self.assertIsInstance(params["media_body"], MediaFileUpload)
        self.assertEqual(params["body"]["status"]["privacyStatus"], "private")
        self.assertEqual(params["body"]["snippet"]["tags"], ["话题", "另一个"])
        self.assertIn("50%", progress[0])

    def test_google_sdk_builds_offline(self):
        from google.auth.credentials import AnonymousCredentials
        from googleapiclient.discovery import build
        from google_auth_oauthlib.flow import InstalledAppFlow
        with patch.object(InstalledAppFlow, "run_local_server", return_value=AnonymousCredentials()), \
             patch("googleapiclient.discovery.build") as make:
            conf = self.root / "client.json"
            conf.write_text('{"installed":{"client_id":"x","client_secret":"y"}}')
            make.return_value.channels.return_value.list.return_value.execute.return_value = {
                "items": [{"snippet": {"title": "测试频道"}, "id": "UC1"}]}
            _, name, cid = youtube_api.connect(conf)
            self.assertEqual((name, cid), ("测试频道", "UC1"))
        real = build("youtube", "v3", credentials=AnonymousCredentials(), static_discovery=True)
        self.assertTrue(callable(real.videos().insert))

    def test_navigation_only(self):
        page = MagicMock()
        for k in ("channels", "youtube"):
            self.store.add([dict(self.spec, platform=k, mode="web")])
            row = self.store.rows()[0]

            def decide(job, spec, msg, choices):
                self.assertEqual([c[0] for c in choices], ["done", "later"])
                return "done"
            runner = Job(self.store, row, decide)
            runner.move(ACTIVE)
            runner.interact(page, PLATFORMS[k])
            self.assertEqual(self.store.rows()[0]["state"], MANUAL)
        page.locator.assert_not_called()

if __name__ == "__main__":
    unittest.main()
