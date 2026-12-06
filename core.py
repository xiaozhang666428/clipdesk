"""Local queue. Each transition and its audit event commit together."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

QUEUED = "待运行"
ACTIVE = "处理中"
WAITING = "等待人工"
CHECK = "待核对"
FAILED = "未开始 · 失败"
MANUAL = "人工确认已提交"
PRIVATE = "API 已上传私密视频"
SKIPPED = "已取消"
VIDEO = {".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp"}


class StateChanged(ValueError):
    """A different action already changed this task's state."""


def media_file(value, extensions):
    path = Path(value).expanduser()
    if path.suffix.lower() not in extensions or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"文件不存在、为空或格式不支持：{path}")
    return str(path.resolve())


def profile_path(root, platform, account):
    # Use the exact user-visible label, including case, independent of NTFS semantics.
    digest = hashlib.sha256(account.encode("utf-8")).hexdigest()[:32]
    return root / "profiles" / platform / digest


def hashtags(raw):
    return list(dict.fromkeys(s.lstrip("#＃") for s in re.split(r"[\s,，]+", raw.strip())
                              if s.lstrip("#＃")))


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "queue.sqlite3"
        with self.db() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL,
                    receipt TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, job INTEGER NOT NULL, at TEXT NOT NULL
                    DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')), message TEXT NOT NULL
                );
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as con, con:
            con.row_factory = sqlite3.Row
            yield con

    def add(self, specs):
        with self.db() as con:
            for spec in specs:
                job = con.execute("INSERT INTO jobs(spec,state) VALUES(?,?)",
                                  (json.dumps(spec, ensure_ascii=False), QUEUED)).lastrowid
                con.execute("INSERT INTO events(job,message) VALUES(?,?)", (job, "已保存平台任务快照"))

    def rows(self):
        with self.db() as con:
            return [dict(row, spec=json.loads(row["spec"])) for row in
                    con.execute("SELECT * FROM jobs ORDER BY id DESC")]

    def history(self, job):
        with self.db() as con:
            return [f"{r[0]}  {r[1]}" for r in
                    con.execute("SELECT at,message FROM events WHERE job=? ORDER BY id", (job,))]

    def note(self, job, message):
        with self.db() as con:
            con.execute("INSERT INTO events(job,message) VALUES(?,?)", (job, message))

    def move(self, job, old, new, detail="", receipt=None):
        with self.db() as con:
            changed = con.execute("UPDATE jobs SET state=?, receipt=COALESCE(?,receipt) "
                                  "WHERE id=? AND state=?", (new, receipt, job, old)).rowcount
            if changed != 1:
                raise StateChanged("任务状态已变化，请重新选择。")
            con.execute("INSERT INTO events(job,message) VALUES(?,?)",
                        (job, f"{new}  {detail}".rstrip()))

    def recover(self):
        for row in self.rows():
            if row["state"] in (ACTIVE, WAITING):
                self.move(row["id"], row["state"], CHECK, "上次运行中断，请先查看平台草稿及作品列表。")

    def retry(self, row, web=False):
        if row["state"] not in (FAILED, CHECK) or row["receipt"]:
            raise ValueError("只能重新排入尚无回执的失败或待核对任务。")
        spec = dict(row["spec"])
        if web:
            spec["mode"] = "web"
        with self.db() as con:
            changed = con.execute("UPDATE jobs SET state=?,spec=? WHERE id=? AND state=? AND receipt='' ",
                                  (QUEUED, json.dumps(spec, ensure_ascii=False), row["id"],
                                   row["state"])).rowcount
            if changed != 1:
                raise StateChanged("任务状态已变化，请重新选择。")
            con.execute("INSERT INTO events(job,message) VALUES(?,?)",
                        (row["id"], "用户核对后重新排队，方式：" + spec["mode"]))
