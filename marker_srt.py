"""CapCut review subtitles. No media or project files are modified."""

from pathlib import Path
from dataclasses import dataclass
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from engine import duration, key, load, stamp
from review import combine, search, srt


FORMATS = ("標記區間", "起訖標記", "關鍵字實際出現時間")
HINTS = (
    "整個區間顯示一條字幕，範圍為命中前後各 30 秒。",
    "開頭字幕的左緣是起點，結尾字幕的右緣是終點。每條最長 2 秒。",
    "字幕左緣是每筆命中時間，最長顯示 2 秒。人工改過的句子可能僅有句首時間。",
)


@dataclass
class Clip:
    path: Path
    length: float
    hits: list
    enabled: bool = True
    problem: str = ""
    identity: str = ""


def marked(marks, length):
    # Read the persisted timestamp directly, even after a temporary search is cleared.
    hits = []
    for token, state in marks.items():
        if state != "標記":
            continue
        at, sep, word = token.partition("|")
        t = float(at)
        if not sep or not word or not 0 <= t <= length:
            raise ValueError("標記時間或內容無效")
        hits.append(dict(t=t, k=word, a=max(0, t - 30), b=min(length, t + 30)))
    return hits


def generate(clips, mode, merge=True, start=0):
    cues = []
    offset = start
    count = 0

    def cue(a, b, text):
        left, right = round((offset + a) * 1000), round((offset + b) * 1000)
        if left < right:
            cues.append(
                dict(a=left / 1000, b=right / 1000, text=" ".join(text.split()))
            )

    for clip in clips:
        if not clip.enabled:
            continue
        if clip.problem:
            raise ValueError(f"{clip.path.name}　{clip.problem}")
        if mode == 2:
            points = {}
            for h in clip.hits:
                t = max(0, min(round(h["t"], 3), clip.length - 0.001))
                points.setdefault(t, []).append(h["k"])
            times = sorted(points)
            for t, nxt in zip(times, times[1:] + [clip.length]):
                count += 1
                cue(
                    t,
                    min(t + 2, nxt),
                    f"【命中 {count:02}】" + "、".join(dict.fromkeys(points[t])),
                )
        else:
            for g in combine(clip.hits, merge):
                count += 1
                words = "、".join(dict.fromkeys(h["k"] for h in g["items"]))
                a, b = g["a"], g["b"]
                if mode == 0:
                    cue(a, b, f"【待確認 {count:02}】{words}")
                else:
                    size = min(2, (b - a) / 2)
                    cue(a, a + size, f"【開始 {count:02}】{words}")
                    cue(b - size, b, f"【結束 {count:02}】{words}")
        offset += clip.length
    return sorted(cues, key=lambda x: (x["a"], x["b"]))


class MarkerDialog(QDialog):
    def __init__(self, host, data):
        super().__init__(host)
        self.host = host
        self.data = data
        self.setWindowTitle("匯出 CapCut 標記 SRT")
        self.resize(850, 540)
        layout = QVBoxLayout(self)

        def bar():
            row = QHBoxLayout()
            layout.addLayout(row)
            return row

        def btn(row, name, fn):
            b = QPushButton(name)
            b.setAutoDefault(False)
            b.clicked.connect(lambda: fn())
            row.addWidget(b)
            return b

        top = bar()
        self.mode = QComboBox()
        self.mode.addItems(FORMATS)
        top.addWidget(self.mode)
        self.scope = QComboBox()
        self.scope.addItems(
            ["已標記全部（含臨時搜尋）", "依目前搜尋條件的全部命中（含未標記）"]
        )
        top.addWidget(self.scope)
        self.merge = QCheckBox("合併相接或重疊區間")
        self.merge.setChecked(host.merge.isChecked())
        top.addWidget(self.merge)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        layout.addWidget(
            QLabel(
                "請勾選 CapCut 時間軸上的完整影片並排好順序。零命中的影片也計入片長。"
            )
        )
        row = bar()
        btn(row, "只選目前影片", lambda: self.select("current"))
        btn(row, "選取批次清單", lambda: self.select("batch"))
        btn(row, "全不選", lambda: self.select("none"))
        btn(row, "上移", lambda: self.move_clip(-1))
        btn(row, "下移", lambda: self.move_clip(1))
        row.addStretch()
        row.addWidget(QLabel("首片起點（秒）"))
        self.initial = QDoubleSpinBox()
        self.initial.setDecimals(3)
        self.initial.setRange(0, 359999)
        row.addWidget(self.initial)
        self.grid = QTableWidget(0, 5)
        self.grid.setHorizontalHeaderLabels(
            ["匯出順序 / 影片", "完整片長", "累計起點", "命中", "狀態"]
        )
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate([120, 120, 65, 165], 1):
            self.grid.setColumnWidth(i, width)
        layout.addWidget(self.grid)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        row = bar()
        row.addStretch()
        btn(row, "取消", self.reject)
        self.write = btn(row, "另存 SRT", self.write_file)
        self.batch_paths = [e.path for e in host.batch.entries]
        paths = list(
            dict.fromkeys(self.batch_paths + ([host.path] if host.path else []))
        )
        self.clips = [Clip(p, 0, [], not host.path or p == host.path) for p in paths]
        self.grid.itemChanged.connect(self.checked)
        self.scope.currentIndexChanged.connect(self.reload)
        self.mode.currentIndexChanged.connect(self.draw)
        self.merge.toggled.connect(self.draw)
        self.initial.valueChanged.connect(self.draw)
        self.reload()

    def reload(self, *_):
        w = self.host
        for clip in self.clips:
            clip.hits = []
            clip.problem = ""
            try:
                identity = key(clip.path)
                if identity != clip.identity:
                    clip.length = duration(clip.path)
                    if not math.isfinite(clip.length) or clip.length <= 0:
                        raise ValueError("片長無效")
                    clip.identity = identity
                base = self.data / identity
                project = base.with_suffix(".project.json")
                if clip.path == w.path and w.project == project:
                    rows, marks = w.rows, w.marks
                else:
                    state = load(project) if project.exists() else {}
                    rows = state.get("rows", [])
                    marks = state.get("marks", {})
                    raw = base.with_suffix(".raw.json")
                    if self.scope.currentIndex() and not rows and raw.exists():
                        rows = load(raw)
                if not self.scope.currentIndex():
                    clip.hits = marked(marks, clip.length)
                else:
                    groups = search(
                        rows,
                        w.db,
                        w.mode.currentText(),
                        w.near.isChecked(),
                        False,
                        clip.length,
                        w.q.text(),
                    )
                    clip.hits = [h for g in groups for h in g["items"]]
            except Exception as exc:
                clip.problem = str(exc)
        self.draw()

    def select(self, which):
        for c in self.clips:
            c.enabled = (which == "current" and c.path == self.host.path) or (
                which == "batch" and c.path in self.batch_paths
            )
        self.draw()

    def checked(self, item):
        if item.column() == 0:
            self.clips[item.row()].enabled = item.checkState() == Qt.Checked
            self.draw()

    def move_clip(self, step):
        i = self.grid.currentRow()
        if i >= 0 and 0 <= i + step < len(self.clips):
            self.clips.insert(i + step, self.clips.pop(i))
            self.draw()
            self.grid.selectRow(i + step)

    def draw(self, *_):
        mode = self.mode.currentIndex()
        self.hint.setText(HINTS[mode])
        self.merge.setEnabled(mode != 2)
        self.grid.blockSignals(True)
        self.grid.setRowCount(len(self.clips))
        offset = self.initial.value()
        for i, c in enumerate(self.clips):
            status = c.problem or ("有命中" if c.hits else "無命中")
            values = [
                c.path.name,
                stamp(c.length) if not c.problem else "—",
                stamp(offset) if c.enabled and not c.problem else "—",
                str(len(c.hits)),
                status,
            ]
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                if not j:
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if c.enabled else Qt.Unchecked)
                item.setToolTip(str(c.path) if not j else value)
                self.grid.setItem(i, j, item)
            if c.enabled and not c.problem:
                offset += c.length
        self.grid.blockSignals(False)
        self.cues = []
        try:
            self.cues = generate(
                self.clips, mode, self.merge.isChecked(), self.initial.value()
            )
            msg = f"勾選 {sum(c.enabled for c in self.clips)} 支　 /　{len(self.cues)} 條字幕　 /　時間軸結束 {stamp(offset)}"
            if not self.cues:
                msg += "　請勾選有標記的影片，或改用全部命中。"
            elif any(x["b"] > y["a"] for x, y in zip(self.cues, self.cues[1:])):
                msg += "　字幕有重疊，建議勾選合併。"
        except ValueError as exc:
            msg = "請確認或取消勾選無法讀取的影片。" + str(exc)
        self.summary.setText(msg)
        self.write.setEnabled(bool(self.cues))

    def write_file(self):
        chosen = [c for c in self.clips if c.enabled]
        if not chosen or not self.cues:
            return
        name = chosen[0].path.stem if len(chosen) == 1 else "CapCut"
        dest = QFileDialog.getSaveFileName(
            self,
            "匯出標記字幕",
            name + "-" + self.mode.currentText() + ".srt",
            "SRT (*.srt)",
        )[0]
        if not dest:
            return
        try:
            if Path(dest).suffix.lower() != ".srt":
                raise ValueError("請使用 .srt 副檔名")
            if any(key(c.path) != c.identity for c in chosen):
                raise ValueError("來源已變更，請重新開啟匯出視窗")
            Path(dest).write_text(srt(self.cues), encoding="utf-8-sig")
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "無法匯出", str(exc))
            return
        self.host.state.setText(f"已匯出 {len(self.cues)} 條字幕　{dest}")
        self.accept()
