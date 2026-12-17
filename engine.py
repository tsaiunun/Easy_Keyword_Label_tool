import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

MODEL = ROOT / "models" / "faster-whisper-small"
BIN = ROOT / "tools" / "ffmpeg" / "bin"
if not (BIN / "ffmpeg.exe").is_file() and shutil.which("ffmpeg.exe"):
    BIN = Path(shutil.which("ffmpeg.exe")).parent


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf8")
    tmp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def key(path):
    st = path.stat()
    return hashlib.sha256(
        f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()
    ).hexdigest()[:20]


def duration(path):
    info = json.loads(
        subprocess.check_output(
            [
                BIN / "ffprobe.exe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=index:format=duration",
                "-of",
                "json",
                path,
            ],
            creationflags=0x08000000,
        )
    )
    if not info.get("streams"):
        raise ValueError("找不到音軌")
    return float(info["format"]["duration"])


def stamp(t):
    sec, ms = divmod(round(t * 1000), 1000)
    return f"{sec // 3600:02}:{sec // 60 % 60:02}:{sec % 60:02}.{ms:03}"


def flags(row, db):
    if row.get("checked"):
        return ""
    s = row["text"]
    reasons = [row["note"]] if row.get("note") else []
    hints = db.get("課程提示詞", [])
    if len(hints) >= 2 and ", ".join(hints[:2]).lower() in s.lower():
        reasons.append("疑似複誦提示詞")
    if re.search(r"(.{1,6})\1{4,}", re.sub(r"\s", "", s)):
        reasons.append("重複")
    if row.get("conf", 1) < 0.65:
        reasons.append("低信心")
    if "待核對" in s or "疑似" in s:
        reasons.append("待核對")
    for k, v in db.get("待審錯字對照", {}).items():
        if k.lower() in s.lower():
            reasons.append(k + " → " + v)
    return "、".join(reasons)


def captions(words):
    parts = []
    for a, b, w, p in words:
        if not w.strip():
            continue
        if (
            not parts
            or a - parts[-1][-1][1] > 0.8
            or (
                (
                    a - parts[-1][0][0] >= 5
                    or len("".join(x[2] for x in parts[-1])) >= 24
                )
                and not re.match("[a-zA-Z]", w)
            )
        ):
            parts.append([])
        parts[-1].append([a, b, w, p])
    out = []
    for i, part in enumerate(parts):
        a = part[0][0]
        b = part[-1][1]
        if i + 1 < len(parts):
            b = min(b, parts[i + 1][0][0])
        if b <= a:
            continue
        out.append(
            dict(
                a=a,
                b=b,
                text="".join(x[2] for x in part).strip(),
                words=part,
                conf=round(sum(x[3] for x in part) / len(part), 3),
            )
        )
    return out


def work(source, out, start, end, prompt, retry):
    if not (MODEL / "model.bin").is_file():
        raise FileNotFoundError("請先執行 02_model.cmd")
    import numpy as np
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    m = WhisperModel(str(MODEL), device="cpu", compute_type="int8", cpu_threads=8)
    engine = m if retry else BatchedInferencePipeline(model=m)
    # Decode sequentially to keep long recordings out of RAM.
    args = [BIN / "ffmpeg.exe", "-nostdin", "-v", "error"]
    if start > 0:
        args += ["-ss", str(start)]
    args += [
        "-i",
        source,
        "-t",
        str(end - start),
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "s16le",
        "pipe:1",
    ]
    total = 0
    words = []
    tail = b""
    with subprocess.Popen(
        args, stdout=subprocess.PIPE, creationflags=0x08000000
    ) as proc:
        while True:
            buf = proc.stdout.read(32000 * 240)
            if not buf:
                break
            offset = start + total - len(tail) / 32000
            audio = np.frombuffer(tail + buf, dtype="<i2").astype("float32") / 32768
            opt = {} if retry else {"batch_size": 5}
            segments, _ = engine.transcribe(
                audio,
                language="zh",
                beam_size=5 if retry else 2,
                temperature=0,
                condition_on_previous_text=False,
                initial_prompt=prompt or None,
                no_repeat_ngram_size=4,
                word_timestamps=True,
                vad_filter=not retry,
                **opt,
            )
            for s in segments:
                for w in s.words or []:
                    a, b = (
                        round(offset + w.start, 3),
                        min(end, round(offset + w.end, 3)),
                    )
                    if (a + b) / 2 < start + total or b < a:
                        continue
                    if words and a < words[-1][1]:
                        a = words[-1][1]
                    if b >= a:
                        words.append([a, b, w.word, round(w.probability, 3)])
            total += len(buf) / 32000
            tail = buf[-64000:]
            print(round(total, 2), flush=True)
        if proc.wait() or not total or total < end - start - 3:
            raise RuntimeError("音軌未完整解碼，請檢查檔案")
    save(out, captions(words))


if __name__ == "__main__":
    src, out, a, b, hint, mode = sys.argv[1:]
    work(src, Path(out), float(a), float(b), hint, mode == "retry")
