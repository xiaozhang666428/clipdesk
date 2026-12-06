"""ClipDesk — Windows desktop queue for creator uploads."""
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from adapters import PLATFORMS
from core import (CHECK, FAILED, IMAGE, QUEUED, SKIPPED, VIDEO, StateChanged, Store,
                  media_file)
from runner import Job, error_label

FIELDS = {"title": "标题", "body": "文案", "tags": "话题（空格或逗号分隔）", "cover": "封面"}
API_LABEL = "官方 API · 私密上传"
WEB_LABEL = "YouTube Studio · 手动"
FONT = ("Microsoft YaHei UI", 10)


def pick_file(var, types):
    name = filedialog.askopenfilename(filetypes=types)
    if name:
        var.set(name)


def asset_entry(frame, row, label, var, types):
    ttk.Label(frame, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 10), pady=5)
    ttk.Entry(frame, textvariable=var).grid(row=row, column=1, sticky="ew", pady=4)
    ttk.Button(frame, text="浏览…", command=lambda: pick_file(var, types)).grid(row=row, column=2, padx=4)


class Fields:
    def __init__(self, frame, data):
        frame.columnconfigure(1, weight=1)
        self.values = {k: tk.StringVar(value=data.get(k, "")) for k in ("title", "tags", "cover")}
        for i, k in enumerate(FIELDS):
            if k == "cover":
                asset_entry(frame, i, "封面（可选）", self.values[k], [("图片", "*.jpg *.jpeg *.png *.webp")])
                continue
            ttk.Label(frame, text=FIELDS[k]).grid(row=i, column=0, sticky="nw", padx=(0, 10), pady=5)
            if k == "body":
                self.body = tk.Text(frame, height=4, wrap="word", font=FONT, relief="solid", borderwidth=1)
                self.body.insert("1.0", data.get(k, ""))
                field = self.body
            else:
                field = ttk.Entry(frame, textvariable=self.values[k])
            field.grid(row=i, column=1, columnspan=2, sticky="ew", pady=4)

    def read(self):
        return dict(body=self.body.get("1.0", "end-1c").strip(),
                    **{k: v.get().strip() for k, v in self.values.items()})


class App:
    def __init__(self, window, store):
        self.window, self.store = window, store
        self.worker = None
        self.stop_after = threading.Event()
        self.requests = queue.Queue()
        self.selected, self.settings, self.setting_buttons = {}, {}, {}
        self.rows = {}
        self.last_rows = []
        self.log_size = None
        window.title("ClipDesk  ·  本地视频分发")
        window.geometry("920x690")
        window.minsize(730, 620)
        window.option_add("*Font", FONT)
        style = ttk.Style()
        style.configure("TButton", padding=(8, 4))
        style.configure("Treeview", rowheight=28)
        header = ttk.Frame(window, padding=(18, 12))
        header.pack(fill="x")
        ttk.Label(header, text="ClipDesk", font=("Segoe UI", 19, "bold")).pack(side="left")
        ttk.Label(header, text="本地视频分发", padding=(12, 5)).pack(side="left")
        ttk.Button(header, text="打开数据目录", command=lambda: os.startfile(self.store.root)).pack(side="right")
        self.tabs = ttk.Notebook(window)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        compose = ttk.Frame(self.tabs, padding=14)
        self.jobs = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(compose, text="  新建分发  ")
        self.tabs.add(self.jobs, text="  任务队列  ")
        self.compose(compose)
        self.queue_view()
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()

    def compose(self, frame):
        file_row = ttk.Frame(frame)
        file_row.pack(fill="x")
        file_row.columnconfigure(1, weight=1)
        self.video = tk.StringVar()
        asset_entry(file_row, 0, "视频文件", self.video, [("视频", "*.mp4 *.mov *.m4v *.mkv *.avi *.webm")])
        common = ttk.LabelFrame(frame, text="共用投稿资料", padding=(10, 5))
        common.pack(fill="x", pady=(9, 8))
        self.common = Fields(common, {})
        targets = ttk.LabelFrame(frame, text="投放平台与账号", padding=8)
        targets.pack(fill="x")
        for i, (key, platform) in enumerate(PLATFORMS.items()):
            cell = ttk.Frame(targets, padding=2)
            cell.grid(row=i // 2, column=i % 2, sticky="ew", padx=4)
            targets.columnconfigure(i % 2, weight=1)
            self.selected[key] = tk.BooleanVar()
            ttk.Checkbutton(cell, text=platform.name, variable=self.selected[key]).pack(side="left")
            btn = ttk.Button(cell, text="默认账号 · 设置", command=lambda k=key: self.configure(k))
            btn.pack(side="right")
            self.setting_buttons[key] = btn
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=10)
        ttk.Label(bar, text="各平台串行处理，登录和提交均由你确认。").pack(side="left")
        ttk.Button(bar, text="加入并运行", command=lambda: self.enqueue(True)).pack(side="right")
        ttk.Button(bar, text="仅加入队列", command=lambda: self.enqueue(False)).pack(side="right", padx=5)

    def configure(self, key):
        old = self.settings.get(key, {})
        win = tk.Toplevel(self.window)
        win.title(PLATFORMS[key].name + " · 投放设置")
        win.transient(self.window)
        win.grab_set()
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        account = tk.StringVar(value=old.get("account", "默认账号"))
        ttk.Label(frame, text="本地账号别名").grid(row=0, column=0, sticky="w")
        ttk.Entry(frame, textvariable=account).grid(row=0, column=1, sticky="ew")
        default_api = (self.store.root / "youtube-client.json").is_file()
        mode = tk.StringVar(value=old.get("method", API_LABEL if default_api else WEB_LABEL))
        if key == "youtube":
            ttk.Label(frame, text="上传方式").grid(row=1, column=0, sticky="w", pady=5)
            ttk.Combobox(frame, textvariable=mode, values=(API_LABEL, WEB_LABEL),
                         state="readonly").grid(row=1, column=1, sticky="ew")
        custom = tk.BooleanVar(value=old.get("custom", False))
        ttk.Checkbutton(frame, text="使用该平台的专用资料（取消勾选以继承共用资料）",
                        variable=custom).grid(row=2, columnspan=2, pady=8, sticky="w")
        pane = ttk.Frame(frame)
        pane.grid(row=3, columnspan=2, sticky="ew")
        fields = Fields(pane, old["data"] if old.get("custom") else self.common.read())

        def save():
            alias = account.get().strip()
            if not alias or len(alias) > 80:
                messagebox.showerror("账号别名", "请输入 1 至 80 个字符。", parent=win)
                return
            self.settings[key] = dict(account=alias, method=mode.get(), custom=custom.get(), data=fields.read())
            self.setting_buttons[key].configure(text=alias[:12] + (" · 专用" if custom.get() else " · 共用"))
            win.destroy()
        ttk.Button(frame, text="保存设置", command=save).grid(row=4, column=1, sticky="e", pady=8)

    def enqueue(self, run):
        try:
            chosen = [k for k, v in self.selected.items() if v.get()]
            if not chosen:
                raise ValueError("请勾选至少一个投放平台。")
            video = media_file(self.video.get(), VIDEO)
            config_exists = (self.store.root / "youtube-client.json").is_file()
            specs = []
            for key in chosen:
                settings = self.settings.get(key, {})
                data = dict(settings["data"] if settings.get("custom") else self.common.read())
                if not data["title"]:
                    raise ValueError(PLATFORMS[key].name + " 缺少标题。")
                if data["cover"]:
                    data["cover"] = media_file(data["cover"], IMAGE)
                api = key == "youtube" and settings.get("method", API_LABEL if config_exists else WEB_LABEL) == API_LABEL
                if api and not config_exists:
                    raise ValueError("请将桌面 OAuth 文件放入数据目录并命名为 youtube-client.json，或选择 Studio。")
                specs.append(dict(data, video=video, platform=key, account=settings.get("account", "默认账号"),
                                  mode="api" if api else "web"))
            self.store.add(specs)
        except (ValueError, OSError) as exc:
            messagebox.showerror("无法加入队列", str(exc))
            return
        self.tabs.select(self.jobs)
        self.refresh()
        if run:
            self.start()

    def queue_view(self):
        f = self.jobs
        self.tree = ttk.Treeview(f, columns=("id", "platform", "account", "title", "state"),
                                 show="headings", height=7, selectmode="browse")
        for k, title, width in zip(self.tree["columns"], ("序号", "平台", "账号别名", "标题", "状态"),
                                   (45, 75, 105, 245, 155)):
            self.tree.heading(k, text=title)
            self.tree.column(k, width=width, minwidth=35, stretch=k in ("account", "title", "state"))
        scroll = ttk.Scrollbar(f, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.detail())
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(8, 3))
        for label, cmd in (("运行队列", self.start), ("本项后暂停", self.pause),
                           ("重试", lambda: self.retry(False)), ("改走网页", lambda: self.retry(True)),
                           ("打开后台核对", self.inspect), ("取消排队", self.cancel)):
            ttk.Button(bar, text=label, command=cmd).pack(side="left", padx=(0, 4))
        self.status = tk.StringVar(value="就绪")
        ttk.Label(f, textvariable=self.status).pack(anchor="w", pady=4)
        self.log = tk.Text(f, height=9, wrap="word", font=FONT, state="disabled", relief="solid", borderwidth=1)
        self.log.pack(fill="both", expand=True)

    def row(self):
        items = self.tree.selection()
        return self.rows.get(int(items[0])) if items else None

    def detail(self):
        row = self.row()
        if row:
            p = row["spec"]
            lines = [f"{PLATFORMS[p['platform']].name} · {p['account']} · {p['mode']}",
                     p["video"], p["title"], p["body"], p["tags"], p["cover"]]
            lines.extend(self.store.history(row["id"]))
            value = "\n".join(filter(None, lines))
            if self.log_size != value:
                self.log.configure(state="normal")
                self.log.delete("1.0", "end")
                self.log.insert("1.0", value)
                self.log.see("end")
                self.log.configure(state="disabled")
                self.log_size = value

    def refresh(self):
        rows = self.store.rows()
        if rows != self.last_rows:
            self.rows = {r["id"]: r for r in rows}
            for r in rows:
                p, i = r["spec"], str(r["id"])
                values = (i, PLATFORMS[p["platform"]].name, p["account"], p["title"], r["state"])
                if self.tree.exists(i):
                    self.tree.item(i, values=values)
                else:
                    self.tree.insert("", "end", iid=i, values=values)
            self.last_rows = rows
            if rows and not self.tree.selection():
                self.tree.selection_set(str(rows[0]["id"]))
        self.detail()

    def retry(self, web):
        row = self.row()
        if not row or row["state"] not in (FAILED, CHECK):
            messagebox.showinfo("重新排队", "请选择失败或待核对的任务。")
            return
        if messagebox.askyesno("重新排队", "已检查对应账号的作品与草稿，确定需要重新上传？"):
            try:
                self.store.retry(row, web)
            except StateChanged as exc:
                messagebox.showinfo("重新排队", str(exc))
            self.refresh()

    def inspect(self):
        row = self.row()
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("队列运行中", "请先完成当前任务并暂停队列。")
            return
        if row and row["state"] == CHECK:
            self.worker = threading.Thread(target=Job(self.store, row, self.ask, inspect_only=True).run,
                                           daemon=True)
            self.worker.start()

    def cancel(self):
        row = self.row()
        if row and row["state"] == QUEUED:
            try:
                self.store.move(row["id"], QUEUED, SKIPPED)
            except StateChanged as exc:
                messagebox.showinfo("取消排队", str(exc))
            self.refresh()

    def pause(self):
        self.stop_after.set()
        self.status.set("当前任务结束后暂停")

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self.stop_after.clear()

        def run():
            try:
                while not self.stop_after.is_set():
                    pending = [r for r in reversed(self.store.rows()) if r["state"] == QUEUED]
                    if not pending:
                        break
                    Job(self.store, pending[0], self.ask).run()
                self.requests.put(("status", "队列已暂停" if self.stop_after.is_set() else "队列已处理完，请查看各项状态。"))
            except Exception as exc:
                self.requests.put(("status", "队列已停，请重启后核对记录：" + error_label(exc)))
        self.status.set("正在按入队顺序处理…")
        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def ask(self, job, spec, msg, choices):
        reply = queue.Queue(maxsize=1)
        self.requests.put(("ask", job, spec, msg, choices, reply))
        return reply.get()

    def popup(self, job, spec, msg, choices, reply):
        win = tk.Toplevel(self.window)
        win.title(f"任务 {job} · " + PLATFORMS[spec["platform"]].name)
        f = ttk.Frame(win, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=PLATFORMS[spec["platform"]].name + "  /  " + spec["account"],
                  font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        ttk.Label(f, text=msg, wraplength=600, justify="left").pack(anchor="w", pady=8)
        fields = {"video": "视频路径", **FIELDS}
        for key, label in fields.items():
            value = spec[key]
            if value:
                line = ttk.Frame(f)
                line.pack(fill="x", pady=2)
                ttk.Label(line, text=label, width=20).pack(side="left")
                ent = ttk.Entry(line, width=46)
                ent.insert(0, value.replace("\n", " "))
                ent.configure(state="readonly")
                ent.pack(side="left", fill="x", expand=True)
                ttk.Button(line, text="复制", command=lambda v=value: self.copy(v)).pack(side="right")
        buttons = ttk.Frame(f)
        buttons.pack(anchor="e", pady=(12, 0))

        def finish(value):
            if value == "done" and not messagebox.askyesno("记录回执", "已核对平台账号、标题与提交回执？", parent=win):
                return
            win.destroy()
            reply.put(value)
        for value, label in choices:
            ttk.Button(buttons, text=label, command=lambda v=value: finish(v)).pack(side="left", padx=2)
        win.protocol("WM_DELETE_WINDOW", lambda: finish("later"))
        win.lift()

    def copy(self, text):
        self.window.clipboard_clear()
        self.window.clipboard_append(text)

    def poll(self):
        while not self.requests.empty():
            kind, *args = self.requests.get_nowait()
            if kind == "ask":
                self.popup(*args)
            else:
                self.status.set(args[0])
        self.refresh()
        self.window.after(650, self.poll)

    def close(self):
        if self.worker and self.worker.is_alive():
            self.pause()
            messagebox.showinfo("队列运行中", "请先在当前任务中完成操作或选择暂缓。处理完本项后即可退出。")
            return
        self.window.destroy()


def main():
    import msvcrt
    root = Path(os.environ["LOCALAPPDATA"]) / "ClipDesk"
    root.mkdir(parents=True, exist_ok=True)
    with (root / "instance.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            messagebox.showinfo("ClipDesk", "此 Windows 用户已打开一个 ClipDesk 窗口。")
            return
        store = Store(root)
        store.recover()
        window = tk.Tk()
        App(window, store)
        window.mainloop()


if __name__ == "__main__":
    main()
