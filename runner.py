from core import (ACTIVE, WAITING, CHECK, FAILED, MANUAL, PRIVATE, QUEUED, IMAGE, VIDEO,
                  StateChanged, media_file, profile_path)
from adapters import PLATFORMS, VIDEO_INPUT, attach, browser_channel, fill_metadata
import youtube_api


def error_label(exc):
    # Raw SDK exceptions can include OAuth URLs, session identifiers or page content.
    status = getattr(getattr(exc, "resp", None), "status", None)
    return type(exc).__name__ + (f" (HTTP {status})" if isinstance(status, int) else "")


class Job:
    def __init__(self, store, row, ask, inspect_only=False):
        self.store, self.id, self.spec = store, row["id"], row["spec"]
        self.ask_ui = ask
        self.inspect_only = inspect_only
        self.state = CHECK if inspect_only else QUEUED
        self.exposed = inspect_only

    def move(self, new, detail="", receipt=None):
        self.store.move(self.id, self.state, new, detail, receipt)
        self.state = new

    def note(self, msg):
        self.store.note(self.id, msg)

    def ask(self, msg, choices):
        self.move(WAITING, msg)
        answer = self.ask_ui(self.id, self.spec, msg, choices)
        self.move(ACTIVE)
        return answer

    def run(self):
        try:
            self.move(ACTIVE)
        except StateChanged:
            return
        try:
            if self.inspect_only:
                self.browser()
                return
            media_file(self.spec["video"], VIDEO)
            if self.spec["cover"]:
                media_file(self.spec["cover"], IMAGE)
            if self.spec["mode"] == "api":
                self.youtube()
            else:
                self.browser()
        except Exception as exc:
            if self.state in (PRIVATE, MANUAL, CHECK, FAILED):
                self.note("收尾时发生错误：" + error_label(exc))
            else:
                hint = ("请核对后台作品和草稿，再决定是否重试。" if self.exposed else
                        "请检查素材路径、网络、依赖、浏览器或 OAuth 配置。")
                self.move(CHECK if self.exposed else FAILED, error_label(exc) + "。" + hint)

    def youtube(self):
        p = self.spec
        self.note("开始桌面 OAuth，请在系统浏览器选择频道账号；授权等待最多 3 分钟。")
        service, name, channel_id = youtube_api.connect(self.store.root / "youtube-client.json")
        answer = self.ask(f"授权频道：{name}（{channel_id}）\n确认后将通过官方 API 私密上传，"
                          "分类为人物与博客。公开范围、受众与审核状态请在 Studio 检查。",
                          [("upload", "确认私密上传"), ("later", "暂缓")])
        if answer != "upload":
            self.move(CHECK, "本次未发出上传请求")
            return
        self.exposed = True
        receipt = youtube_api.upload(service, p, self.note)
        if not receipt:
            raise ValueError("API 未返回视频 ID")
        self.move(PRIVATE, "视频 ID：" + receipt, receipt=receipt)
        if p["cover"]:
            try:
                youtube_api.set_cover(service, receipt, p["cover"])
                self.note("API 已接受自定义缩略图")
            except Exception as exc:
                self.note("封面设置失败 " + error_label(exc) + "。请在 Studio 修改同一视频的封面。")

    def browser(self):
        from playwright.sync_api import sync_playwright
        p = self.spec
        platform = PLATFORMS[p["platform"]]
        with sync_playwright() as playwright:
            profile = profile_path(self.store.root, p["platform"], p["account"])
            context = playwright.chromium.launch_persistent_context(
                str(profile), headless=False, channel=browser_channel(), no_viewport=True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                self.exposed = True
                try:
                    page.goto(platform.url, wait_until="domcontentloaded", timeout=35000)
                except Exception as exc:
                    self.note("导航未完成 " + error_label(exc) + "，请手动进入官方投稿页：" + platform.url)
                self.interact(page, platform)
            finally:
                context.close()

    def interact(self, page, platform):
        hint = ("请在可见浏览器核对账号，完成登录、扫码或验证码，进入视频投稿页。"
                "手动操作时可复制下列素材。")
        if self.inspect_only:
            hint = "请进入该账号的草稿与作品列表核对上次提交结果。此窗口只供人工核对。"
        attempted = set()
        while True:
            choices = []
            if not self.inspect_only and platform.paths and not page.is_closed():
                if "video" not in attempted:
                    choices.append(("video", "已就绪，选入视频"))
                if "fields" not in attempted:
                    choices.append(("fields", "编辑器已就绪，填入资料"))
            choices += [("done", "后台已显示提交回执"), ("later", "结束并稍后核对")]
            action = self.ask(hint, choices)
            if action == "done":
                self.move(MANUAL, "操作者在平台后台看到提交回执；公开和过审状态请以平台为准。")
                return
            if action == "later":
                self.move(CHECK, "请核对平台结果，已关闭本次浏览器。")
                return
            attempted.add(action)
            try:
                if action == "video":
                    ok = attach(page, platform, VIDEO_INPUT, self.spec["video"])
                    hint = ("已向文件控件传入视频。请等待平台处理，编辑器出现后再填入资料。" if ok else
                            "未找到唯一匹配的空视频控件。请手动选择视频，等待编辑器就绪。")
                else:
                    hint = fill_metadata(page, platform, self.spec)
            except Exception as exc:
                hint = "辅助操作未完成：" + error_label(exc) + "。请检查页面并手动补齐。"
            self.note(hint)
            hint += "\n请在平台完成预览、话题选择和最终提交，看到回执后再记录结果。"
