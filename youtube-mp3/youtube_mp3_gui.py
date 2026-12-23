"""유튜브 링크의 영상을 MP3 또는 MP4로 저장하는 GUI. Windows exe의 진입점이다.

`--check <mp3|mp4> <링크> <폴더>`로 실행하면 창 없이 한 번 다운로드하고 종료한다(빌드 검증용).
"""

import logging
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, ttk

import imageio_ffmpeg

from youtube_mp3 import download_mp3, download_mp4

DOWNLOADERS = {"mp3": download_mp3, "mp4": download_mp4}
PARALLEL_DOWNLOADS = 3

# 콘솔 없는 exe에서는 표준 출력이 None이라 출력 시도가 오류가 될 수 있다
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def bundled_tools() -> dict:
    """함께 포함된 ffmpeg와 QuickJS를 쓰도록 하는 yt-dlp 옵션."""
    options = {"ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe()}
    if getattr(sys, "frozen", False):
        # Deno보다 느리지만 약 40MB 작아 exe에는 QuickJS를 넣는다
        options["js_runtimes"] = {"quickjs": {"path": str(Path(sys._MEIPASS) / "qjs.exe")}}
    return options


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        # tkinter는 메인 스레드에서만 다룰 수 있어 작업 스레드는 큐로 알린다
        self.events: queue.Queue = queue.Queue()
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.format = tk.StringVar(value="mp3")
        self.workers = tk.IntVar(value=1)
        self.status = tk.StringVar(value="유튜브 링크를 붙여넣고 다운로드를 누르세요.")
        self.percents: dict[str, float] = {}
        self.messages: dict[str, str] = {}
        self.results: dict[str, bool] = {}

        root.title("유튜브 MP3/MP4 다운로더")
        root.resizable(False, False)
        frame = ttk.Frame(root, padding=16)
        frame.grid()

        ttk.Label(frame, text="유튜브 링크\n(한 줄에 하나)").grid(row=0, column=0, sticky="nw")
        self.urls = tk.Text(frame, width=64, height=6, wrap="none", undo=True)
        self.urls.grid(row=0, column=1, padx=8, pady=4)
        self.urls.focus()
        self.button = ttk.Button(frame, text="다운로드", command=self.start)
        self.button.grid(row=0, column=2, sticky="ns", pady=4)

        ttk.Label(frame, text="저장 폴더").grid(row=1, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.folder, state="readonly").grid(
            row=1, column=1, padx=8, pady=4, sticky="ew"
        )
        ttk.Button(frame, text="변경", command=self.choose_folder).grid(row=1, column=2)
        ttk.Button(frame, text="폴더 열기", command=self.open_folder).grid(row=2, column=2)

        self.add_choices(
            frame, 2, "형식", self.format, (("mp3", "MP3 (음악)"), ("mp4", "MP4 (영상)"))
        )
        self.add_choices(
            frame,
            3,
            "방식",
            self.workers,
            ((1, "순서대로"), (PARALLEL_DOWNLOADS, f"동시에 (최대 {PARALLEL_DOWNLOADS}개)")),
        )

        # 기본 행 높이는 고해상도 화면에서 글자가 잘린다
        ttk.Style().configure(
            "Treeview", rowheight=font.nametofont("TkDefaultFont").metrics("linespace") + 6
        )
        self.table = ttk.Treeview(
            frame, columns=("title", "state"), show="headings", height=6, selectmode="browse"
        )
        self.table.heading("title", text="영상", anchor="w")
        self.table.heading("state", text="상태", anchor="w")
        self.table.column("title", width=420)
        self.table.column("state", width=180)
        self.table.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        scrollbar = ttk.Scrollbar(frame, command=self.table.yview)
        scrollbar.grid(row=4, column=3, sticky="ns", pady=(12, 0))
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.bind("<<TreeviewSelect>>", self.show_message)

        self.progress = ttk.Progressbar(frame, maximum=100)
        self.progress.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(12, 6))
        ttk.Label(frame, textvariable=self.status, wraplength=600).grid(
            row=6, column=0, columnspan=3, sticky="w"
        )
        self.poll()

    def add_choices(self, frame, row, label, variable, choices):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w")
        group = ttk.Frame(frame)
        group.grid(row=row, column=1, padx=8, pady=4, sticky="w")
        for value, text in choices:
            ttk.Radiobutton(group, text=text, value=value, variable=variable).pack(
                side="left", padx=(0, 12)
            )

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.folder.get())
        if folder:
            self.folder.set(str(Path(folder)))

    def open_folder(self):
        folder = Path(self.folder.get())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError as error:
            self.status.set(f"폴더를 열 수 없습니다.\n{error}")

    def show_message(self, _event):
        for row in self.table.selection():
            if row in self.messages:
                self.status.set(self.messages[row])

    def start(self):
        urls = list(dict.fromkeys(self.urls.get("1.0", "end").split()))
        if not urls:
            self.status.set("링크를 입력하세요.")
            return
        self.button.state(["disabled"])
        self.progress["value"] = 0
        self.table.delete(*self.table.get_children())
        self.messages.clear()
        self.results.clear()

        jobs: queue.Queue = queue.Queue()
        self.percents = {}
        for url in urls:
            row = self.table.insert("", "end", values=(url, "대기 중"))
            self.percents[row] = 0
            jobs.put((row, url))
        self.status.set(f"{len(urls)}개를 다운로드하는 중...")
        # 창을 닫으면 바로 종료되도록 데몬 스레드를 쓴다
        for _ in range(min(self.workers.get(), len(urls))):
            threading.Thread(
                target=self.work,
                args=(jobs, self.format.get(), Path(self.folder.get())),
                daemon=True,
            ).start()

    def work(self, jobs: queue.Queue, file_format: str, folder: Path):
        while True:
            try:
                row, url = jobs.get_nowait()
            except queue.Empty:
                return
            self.events.put({"row": row, "state": "정보 확인 중..."})
            try:
                path = DOWNLOADERS[file_format](
                    url,
                    folder,
                    color="never",
                    progress_hooks=[lambda info, row=row: self.on_progress(row, info)],
                    **bundled_tools(),
                )
            except Exception as error:
                self.events.put(
                    {"row": row, "state": "실패", "ok": False, "message": str(error)}
                )
            else:
                self.events.put(
                    {"row": row, "state": "완료", "ok": True, "message": f"저장 완료: {path}"}
                )

    def on_progress(self, row: str, info: dict):
        event = {"row": row, "title": info["info_dict"].get("title")}
        if info["status"] == "finished":
            self.events.put(event | {"state": "파일 처리 중..."})
        elif info["status"] == "downloading":
            total = info.get("total_bytes") or info.get("total_bytes_estimate")
            if total:
                percent = min(100, info["downloaded_bytes"] / total * 100)
                # MP4는 영상과 음성을 따로 받아 진행률이 두 번 올라간다
                part = "음성" if info["info_dict"].get("vcodec") == "none" else "영상"
                self.events.put(
                    event | {"percent": percent, "state": f"{part} 받는 중... {percent:.0f}%"}
                )

    def poll(self):
        while not self.events.empty():
            self.apply(self.events.get())
        self.root.after(100, self.poll)

    def apply(self, event: dict):
        row = event["row"]
        self.table.set(row, "state", event["state"])
        if event.get("title"):
            self.table.set(row, "title", event["title"])
        self.percents[row] = max(self.percents[row], event.get("percent", 0))
        if "ok" in event:
            self.percents[row] = 100
            self.messages[row] = event["message"]
            self.results[row] = event["ok"]
        self.progress["value"] = sum(self.percents.values()) / len(self.percents)

        if "ok" in event and len(self.results) == len(self.percents):
            self.button.state(["!disabled"])
            if len(self.results) == 1:
                self.status.set(event["message"])
                return
            failed = list(self.results.values()).count(False)
            summary = f"완료 {len(self.results) - failed}개, 실패 {failed}개"
            if failed:
                summary += " (실패한 항목을 누르면 이유가 표시됩니다.)"
            self.status.set(summary)


def check(file_format: str, url: str, folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=folder / "check.log", level=logging.DEBUG, encoding="utf-8"
    )
    log = logging.getLogger("check")
    try:
        path = DOWNLOADERS[file_format](url, folder, logger=log, **bundled_tools())
        log.info("saved: %s", path)
    except Exception:
        log.exception("failed")
        return 1
    return 0


def main() -> int:
    if len(sys.argv) == 5 and sys.argv[1] == "--check":
        return check(sys.argv[2], sys.argv[3], Path(sys.argv[4]))

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 고해상도 화면에서 흐려짐 방지
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
