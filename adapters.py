"""Rules for visible creator pages. No final-submit selectors."""
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from core import hashtags

@dataclass(frozen=True)
class Platform:
    name: str
    url: str
    paths: tuple = ()
    title: str = ""
    body: str = ""

PLATFORMS = {
    "tiktok": Platform("TikTok", "https://www.tiktok.com/tiktokstudio/upload",
                       ("/tiktokstudio/upload", "/creator-center/upload"),
                       body='[contenteditable=true][data-e2e*="caption"]'),
    "xhs": Platform("小红书", "https://creator.xiaohongshu.com/publish/publish?target=video",
                    ("/publish/publish",), 'input[placeholder*="标题"]',
                    '[contenteditable=true].tiptap,[contenteditable=true][data-placeholder*="正文"]'),
    "kuaishou": Platform("快手", "https://cp.kuaishou.com/article/publish/video",
                         ("/article/publish/video",), body='textarea[placeholder*="描述"],'
                         '[contenteditable=true][data-placeholder*="描述"]'),
    "douyin": Platform("抖音", "https://creator.douyin.com/creator-micro/content/upload",
                       ("/creator-micro/content/upload", "/creator-micro/content/post/video",
                        "/creator-micro/content/publish"),
                       'input[placeholder*="标题"]',
                       '[contenteditable=true][data-placeholder*="描述"],textarea[placeholder*="描述"]'),
    "youtube": Platform("YouTube", "https://studio.youtube.com/"),
    "bili": Platform("B站", "https://member.bilibili.com/platform/upload/video/frame",
                     ("/platform/upload/video",), 'input[placeholder*="标题"]',
                     'textarea[placeholder*="简介"],[contenteditable=true][data-placeholder*="简介"]'),
    "channels": Platform("微信视频号", "https://channels.weixin.qq.com/platform/post/create"),
}

VIDEO_INPUT = ('input[type=file][accept*="video" i],input[type=file][accept*=".mp4" i]')
COVER_INPUT = ('input[type=file][accept*="image" i][aria-label*="封面"],'
               'input[type=file][accept*="image" i][aria-label*="cover" i]')


def allowed(url, platform):
    target, official = urlsplit(url), urlsplit(platform.url)
    return (target.scheme == "https" and target.netloc == official.netloc
            and any(target.path == p or target.path.startswith(p + "/") for p in platform.paths))


def draft_body(spec, platform):
    parts = [spec["body"], " ".join("#" + tag for tag in hashtags(spec["tags"]))]
    if not platform.title:
        parts.insert(0, spec["title"])
    return "\n".join(filter(None, parts))


def one(page, selector):
    if selector:
        matches = page.locator(selector)
        if matches.count() == 1:
            return matches.first
    return None


def attach(page, platform, selector, path):
    if not allowed(page.url, platform):
        return False
    item = one(page, selector)
    if item is None or not item.is_enabled() or item.evaluate("el => el.files.length > 0"):
        return False
    item.set_input_files(path, timeout=4000)
    return True


def fill_empty(page, platform, selector, text):
    if not text or not allowed(page.url, platform):
        return False
    item = one(page, selector)
    if item is None or not item.is_visible() or not item.is_editable():
        return False
    if item.evaluate("el => (el.value ?? el.innerText ?? '').trim()"):
        return False
    item.fill(text, timeout=4000)
    return True


def fill_metadata(page, platform, spec):
    results = []
    for label, sel, value in (("标题", platform.title, spec["title"]),
                              ("文案及话题", platform.body, draft_body(spec, platform))):
        if sel and value:
            ok = fill_empty(page, platform, sel, value)
            results.append(label + ("已填入" if ok else "请人工核对或填写"))
    if spec["cover"]:
        ok = attach(page, platform, COVER_INPUT, spec["cover"])
        results.append("封面" + ("已选入" if ok else "请手动选择"))
    return "；".join(results) or "请核对页面字段"


def browser_channel():
    import os
    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").is_file():
            return "msedge"
    return None
