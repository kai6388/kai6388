"""유튜브 링크의 영상을 MP3로 저장한다.

사용법:
    python youtube_mp3.py              # 실행 후 링크 입력
    python youtube_mp3.py "<링크>"     # 링크를 바로 전달
"""

import shutil
import sys
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

OUTPUT_DIR = Path(__file__).resolve().parent / "downloads"


def download_mp3(url: str, output_dir: Path = OUTPUT_DIR, **extra_options) -> Path:
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(output_dir / "%(title).150B [%(id)s].%(ext)s"),
        "noplaylist": True,  # 재생목록이 포함된 링크여도 해당 영상만 받는다
        "js_runtimes": {"deno": {}, "node": {}},
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
        **extra_options,
    }
    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
    return Path(info["requested_downloads"][0]["filepath"])


def main() -> int:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("ffmpeg가 필요합니다. 설치 후 다시 실행하세요.", file=sys.stderr)
        return 1

    url = sys.argv[1] if len(sys.argv) > 1 else input("유튜브 링크: ").strip()
    if not url:
        print("링크를 입력하세요.", file=sys.stderr)
        return 1

    try:
        path = download_mp3(url)
    except DownloadError:
        # 상세 원인은 yt-dlp가 이미 출력했다
        print("다운로드에 실패했습니다.", file=sys.stderr)
        return 1

    print(f"저장 완료: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
