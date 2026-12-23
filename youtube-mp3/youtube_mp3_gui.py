"""유튜브 링크의 영상을 MP3로 저장하는 GUI. Windows exe의 진입점이다.

`--check <링크> <폴더>`로 실행하면 창 없이 한 번 다운로드하고 종료한다(빌드 검증용).
"""

import logging
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import imageio_ffmpeg

from youtube_mp3 import download_mp3

# 콘솔 없는 exe에서는 표준 출력이 None이라 출력 시도가 오류가 될 수 있다
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def bundled_tools() -> dict:
    """함께 포함된 ffmpeg와 Deno를 쓰도록 하는 yt-dlp 옵션."""
    if getattr(sys, "frozen", False):
        deno_path = str(Path(sys._MEIPASS) / "deno.exe")
    else:
        import deno

        deno_path = deno.find_deno_bin()
    return {
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "js_runtimes": {"deno": {"path": deno_path}},
    }


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        # tkinter는 메인 스레드에서만 다룰 수 있어 작업 스레드는 큐로 알린다
        self.events: queue.Queue = queue.Queue()
        self.url = tk.StringVar()
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.status = tk.StringVar(value="유튜브 링크를 붙여넣고 다운로드를 누르세요.")

        root.title("유튜브 MP3 다운로더")
        root.resizable(False, False)
        frame = ttk.Frame(root, padding=16)
        frame.grid()

        ttk.Label(frame, text="유튜브 링크").grid(row=0, column=0, sticky="w")
        self.url_entry = ttk.Entry(frame, textvariable=self.url, width=56)
        self.url_entry.grid(row=0, column=1, padx=8, pady=4)
        self.url_entry.bind("<Return>", lambda _: self.start())
        self.url_entry.focus()
        self.button = ttk.Button(frame, text="다운로드", command=self.start)
        self.button.grid(row=0, column=2)

        ttk.Label(frame, text="저장 폴더").grid(row=1, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.folder, state="readonly").grid(
            row=1, column=1, padx=8, pady=4, sticky="ew"
        )
        ttk.Button(frame, text="변경", command=self.choose_folder).grid(row=1, column=2)

        self.progress = ttk.Progressbar(frame, maximum=100)
        self.progress.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 6))
        ttk.Label(frame, textvariable=self.status, wraplength=560).grid(
            row=3, column=0, columnspan=3, sticky="w"
        )
        self.poll()

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.folder.get())
        if folder:
            self.folder.set(str(Path(folder)))

    def start(self):
        if self.button.instate(["disabled"]):
            return
        url = self.url.get().strip()
        if not url:
            self.status.set("링크를 입력하세요.")
            return
        self.button.state(["disabled"])
        self.progress["value"] = 0
        self.status.set("영상 정보를 확인하는 중...")
        threading.Thread(
            target=self.work, args=(url, Path(self.folder.get())), daemon=True
        ).start()

    def work(self, url: str, folder: Path):
        try:
            path = download_mp3(
                url,
                folder,
                color="never",
                progress_hooks=[self.on_progress],
                **bundled_tools(),
            )
        except Exception as error:
            self.events.put(("done", 0, f"다운로드에 실패했습니다.\n{error}"))
        else:
            self.events.put(("done", 100, f"저장 완료: {path}"))

    def on_progress(self, info: dict):
        if info["status"] == "finished":
            self.events.put(("progress", 100, "MP3로 변환하는 중..."))
        elif info["status"] == "downloading":
            total = info.get("total_bytes") or info.get("total_bytes_estimate")
            if total:
                percent = min(100, info["downloaded_bytes"] / total * 100)
                self.events.put(("progress", percent, f"다운로드 중... {percent:.0f}%"))

    def poll(self):
        while not self.events.empty():
            kind, percent, message = self.events.get()
            self.progress["value"] = percent
            self.status.set(message)
            if kind == "done":
                self.button.state(["!disabled"])
        self.root.after(100, self.poll)


def check(url: str, folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=folder / "check.log", level=logging.DEBUG, encoding="utf-8"
    )
    log = logging.getLogger("check")
    try:
        log.info("saved: %s", download_mp3(url, folder, logger=log, **bundled_tools()))
    except Exception:
        log.exception("failed")
        return 1
    return 0


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--check":
        return check(sys.argv[2], Path(sys.argv[3]))

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 고해상도 화면에서 흐려짐 방지
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
