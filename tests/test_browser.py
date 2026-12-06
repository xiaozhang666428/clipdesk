"""Offline real-browser exercise. Intercept every page request before navigation."""
import os
import tempfile
import unittest
from pathlib import Path

from adapters import PLATFORMS, VIDEO_INPUT, attach, browser_channel, fill_metadata
from core import profile_path
from playwright.sync_api import sync_playwright

HTML = """<meta charset=utf-8><input type=file accept='video/mp4'>
<input placeholder='输入标题'><div contenteditable=true class=tiptap></div>
<input type=file accept='image/jpeg' aria-label='封面'>
<button onclick="window.submitted=true">发布</button>"""


class BrowserTests(unittest.TestCase):
    def test_persistent_context_and_handoff(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
            root = Path(temp)
            spec = dict(title="测试标题", body="多行\n文案", tags="演示", video=str(root / "短片.mp4"),
                        cover=str(root / "图.jpg"))
            Path(spec["video"]).write_bytes(b"fixture")
            Path(spec["cover"]).write_bytes(b"fixture")
            platform = PLATFORMS["xhs"]

            def open_profile(account):
                ctx = pw.chromium.launch_persistent_context(
                    str(profile_path(root, "xhs", account)), channel=browser_channel(),
                    headless=os.getenv("CLIPDESK_HEADED_TEST") != "1", service_workers="block")
                ctx.route("**/*", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=HTML))
                page = ctx.pages[0]
                page.goto(platform.url)
                return ctx, page

            ctx, page = open_profile("A")
            try:
                self.assertTrue(attach(page, platform, VIDEO_INPUT, spec["video"]))
                self.assertFalse(attach(page, platform, VIDEO_INPUT, spec["video"]))
                msg = fill_metadata(page, platform, spec)
                self.assertIn("封面已选入", msg)
                self.assertEqual(page.locator("[contenteditable]").inner_text(), "多行\n文案\n#演示")
                self.assertEqual(page.locator('input[type=file]').first.evaluate("e=>e.files[0].name"), "短片.mp4")
                title = page.locator("[placeholder]")
                title.fill("人工编辑")
                fill_metadata(page, platform, spec)
                self.assertEqual(title.input_value(), "人工编辑")
                self.assertFalse(page.evaluate("Boolean(window.submitted)"))
                page.reload()
                page.evaluate("document.body.appendChild(document.querySelector('input').cloneNode())")
                self.assertFalse(attach(page, platform, VIDEO_INPUT, spec["video"]))
                page.evaluate("localStorage.setItem('marker','only-A')")
                page.goto("https://creator.xiaohongshu.com/login")
                self.assertFalse(attach(page, platform, VIDEO_INPUT, spec["video"]))
                for key in ("tiktok", "kuaishou", "douyin", "bili"):
                    other = PLATFORMS[key]
                    page.goto(other.url)
                    self.assertTrue(attach(page, other, VIDEO_INPUT, spec["video"]))
            finally:
                ctx.close()
            for label, expected in (("A", "only-A"), ("B", None)):
                ctx, page = open_profile(label)
                try:
                    self.assertEqual(page.evaluate("localStorage.getItem('marker')"), expected)
                finally:
                    ctx.close()
