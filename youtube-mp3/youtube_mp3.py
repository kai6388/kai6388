"""유튜브 링크의 영상을 MP3로 저장한다.

사용법:
    python youtube_mp3.py              # 실행 후 링크 입력
    python youtube_mp3.py "<링크>"     # 링크를 바로 전달
"""

import shutil
import sys
import tempfile
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

OUTPUT_DIR = Path(__file__).resolve().parent / "downloads"


def _download(url: str, output_dir: Path, options: dict) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    # 저장 폴더에서 바로 작업하면 변환용 원본을 지울 때 기존 파일까지 지울 수 있어
    # 임시 폴더에서 작업하고 완성된 파일만 옮긴다
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
        options = {
            "outtmpl": str(Path(temp_dir) / "%(title).150B [%(id)s].%(ext)s"),
            "noplaylist": True,  # 재생목록이 포함된 링크여도 해당 영상만 받는다
            "js_runtimes": {"deno": {}, "node": {}},
            **options,
        }
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
        source = Path(info["requested_downloads"][0]["filepath"])
        return Path(shutil.move(source, output_dir / source.name))


def download_mp3(url: str, output_dir: Path = OUTPUT_DIR, **extra_options) -> Path:
    options = {
        "format": "bestaudio/best",
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    return _download(url, output_dir, options | extra_options)


def download_mp4(url: str, output_dir: Path = OUTPUT_DIR, **extra_options) -> Path:
    options = {
        "format": "bv*+ba/b",
        # Windows 기본 플레이어에서 재생되는 H.264/AAC를 화질보다 우선한다
        "format_sort": ["vcodec:h264", "res", "acodec:m4a"],
        "merge_output_format": "mp4",
        "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
    }
    return _download(url, output_dir, options | extra_options)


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
