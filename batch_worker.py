"""Run one uncached recording outside the GUI process."""

import math
import sys
import uuid
from pathlib import Path

from engine import duration, key, load, work


def transcribe(path, folder, expected, prompt):
    if key(path) != expected:
        raise RuntimeError("來源已變更，請重新加入")
    seconds = duration(path)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("無法取得有效片長")
    print("duration", seconds, flush=True)
    raw = folder / (expected + ".raw.json")
    project = folder / (expected + ".project.json")
    if raw.exists() or project.exists():
        raise RuntimeError("已有其他工作建立紀錄，請重新整理")
    temp = folder / (uuid.uuid4().hex + ".json")
    try:
        work(str(path), temp, 0, seconds, prompt, False)
        if not load(temp):
            raise ValueError("未辨識到語音")
        if key(path) != expected or project.exists():
            raise RuntimeError("檔案或專案已變更，保留現有資料")
        # On Windows rename refuses to replace an existing result.
        temp.rename(raw)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        transcribe(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
    except Exception as exc:
        print("處理失敗 " + str(exc), file=sys.stderr)
        sys.exit(1)
