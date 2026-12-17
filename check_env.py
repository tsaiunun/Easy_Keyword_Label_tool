"""Check the portable installation without loading any user project."""

import subprocess
import sys

from download_model import FILES, valid
from engine import BIN, MODEL


def check():
    print("Python", sys.version.split()[0])
    from faster_whisper import WhisperModel
    from PySide6 import __version__
    from PySide6.QtMultimedia import QAudioBufferOutput

    print("PySide6", __version__, QAudioBufferOutput.__name__)
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        exe = BIN / name
        version = subprocess.check_output(
            [exe, "-version"], text=True, errors="replace"
        )
        print(version.splitlines()[0])
    for name, sha in FILES.items():
        if not valid(MODEL / name, sha):
            raise RuntimeError(f"{name} 缺少或校驗失敗，請執行 02_model.cmd")
    WhisperModel(str(MODEL), device="cpu", compute_type="int8", local_files_only=True)
    print("Whisper Small CPU INT8 OK")


if __name__ == "__main__":
    try:
        check()
    except Exception as exc:
        print("檢查失敗", exc)
        sys.exit(1)
