"""YouTube Data API v3. Desktop OAuth tokens live only for this run."""
import json
import mimetypes
from pathlib import Path
from core import hashtags

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]


def connect(config_path):
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    config = json.loads(config_path.read_text(encoding="utf-8-sig")).get("installed", {})
    if not config.get("client_id") or not config.get("client_secret"):
        raise ValueError("需要 Google 桌面应用 OAuth JSON")
    config = {"installed": {"client_id": config["client_id"], "client_secret": config["client_secret"],
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                            "token_uri": "https://oauth2.googleapis.com/token"}}
    flow = InstalledAppFlow.from_client_config(config, SCOPES, autogenerate_code_verifier=True)
    credentials = flow.run_local_server(host="127.0.0.1", port=0, timeout_seconds=180,
                                        authorization_prompt_message=None, prompt="select_account consent",
                                        success_message="Authorization received. Return to ClipDesk.")
    service = build("youtube", "v3", credentials=credentials, cache_discovery=False)
    items = service.channels().list(part="snippet", mine=True).execute().get("items", [])
    if len(items) != 1:
        raise ValueError("授权结果必须明确对应一个频道")
    return service, items[0]["snippet"]["title"], items[0]["id"]


def upload(service, spec, progress):
    from googleapiclient.http import MediaFileUpload
    media = MediaFileUpload(spec["video"], mimetype=mimetypes.guess_type(spec["video"])[0] or "video/*",
                            chunksize=8 * 1024 * 1024, resumable=True)
    try:
        request = service.videos().insert(
            part="snippet,status", notifySubscribers=False,
            body={"snippet": {"title": spec["title"], "description": spec["body"],
                              "tags": hashtags(spec["tags"]), "categoryId": "22"},
                  "status": {"privacyStatus": "private"}}, media_body=media)
        result = None
        bucket = -1
        while result is None:
            status, result = request.next_chunk(num_retries=2)
            if status and int(status.progress() * 10) > bucket:
                bucket = int(status.progress() * 10)
                progress(f"私密上传进度 {int(status.progress() * 100)}%")
        return result["id"]
    finally:
        media.stream().close()


def set_cover(service, video_id, path):
    from googleapiclient.http import MediaFileUpload
    media = MediaFileUpload(path, mimetype=mimetypes.guess_type(Path(path).name)[0] or "image/jpeg")
    try:
        service.thumbnails().set(videoId=video_id, media_body=media).execute()
    finally:
        media.stream().close()
