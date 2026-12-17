"""Field-aware real-time display and full-rate preview settings."""

import json
import subprocess
from fractions import Fraction

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame, QVideoSink

from engine import BIN

INTERLACED = {"tt", "bb", "tb", "bt"}


def video_info(path):
    info = json.loads(
        subprocess.check_output(
            [
                BIN / "ffprobe.exe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=field_order,avg_frame_rate,r_frame_rate,height",
                "-of",
                "json",
                path,
            ],
            creationflags=0x08000000,
        )
    )
    streams = info.get("streams", [])
    if not streams:
        return None
    stream = streams[0]
    rate = 0
    for name in ["avg_frame_rate", "r_frame_rate"]:
        try:
            rate = float(Fraction(stream.get(name, "0")))
        except (ZeroDivisionError, ValueError):
            continue
        if rate > 0:
            break
    return stream.get("field_order", "unknown"), rate, stream.get("height", 0)


def preview_filter(info):
    filters = []
    if info[0] in INTERLACED:
        parity = "tff" if info[0] in ("tt", "bt") else "bff"
        filters.append(f"bwdif=mode=send_frame:parity={parity}:deint=all")
    filters.append("scale=-2:720")
    return ",".join(filters)


def interpolate(image, bottom):
    # Use a single temporal field. Reconstruct missing lines with Qt's
    # bilinear scaler, avoiding a second decoder and any audio clock changes.
    image = image.convertToFormat(QImage.Format_RGB32)
    stride = image.bytesPerLine()
    height = image.height() // 2
    width = image.width()
    if height < 2:
        return image
    # QImage requires the full final stride even when the last row is unused.
    data = image.constBits()
    if bottom:
        data = data[stride:].tobytes() + bytes(stride)
    field = QImage(data, width, height, stride * 2, QImage.Format_RGB32)
    return field.scaled(image.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class VideoView(QObject):
    def __init__(self, player, widget):
        super().__init__(widget)
        self.player = player
        self.screen = widget.videoSink()
        self.input = QVideoSink(self)
        self.input.videoFrameChanged.connect(self.present)
        self.bottom = False

    def configure(self, field):
        self.bottom = field in ("bb", "tb")
        self.player.setVideoSink(self.input if field in INTERLACED else self.screen)
        self.screen.setVideoFrame(QVideoFrame())

    @Slot(QVideoFrame)
    def present(self, frame):
        if self.player.videoSink() != self.input:
            return
        if not frame.isValid():
            self.screen.setVideoFrame(frame)
            return
        image = frame.toImage()
        if image.isNull():
            self.screen.setVideoFrame(frame)
            return
        result = QVideoFrame(interpolate(image, self.bottom))
        result.setStartTime(frame.startTime())
        result.setEndTime(frame.endTime())
        self.screen.setVideoFrame(result)
