import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from engine import ROOT, key, load, save

EXT = ".m2ts .mts .ts .mp4 .mov .avi .mkv .webm .mp3 .wav .m4a .flac".split()
FILTER = "影音 (" + " ".join("*" + x for x in EXT) + ")"
READY = {"已完成", "已有紀錄"}


@dataclass
class Entry:
    path: Path
    state: str = "待辨識"
    note: str = ""
    identity: str = ""


def natural(path):
    return [
        int(s) if s.isdecimal() else s.casefold() for s in re.split(r"(\d+)", path.name)
    ]


def action(layout, text, callback):
    btn = QPushButton(text)
    btn.clicked.connect(lambda: callback())
    layout.addWidget(btn)
    return btn


class BatchPanel(QWidget):
    def __init__(self, window, data, toolbar):
        super().__init__()
        self.host = window
        self.data = data
        self.manifest = data / "batch.json"
        self.entries = []
        self.running = False
        self.paused = False
        self.proc = None
        self.pick = QComboBox()
        self.pick.setMinimumContentsLength(18)
        self.pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.pick.setPlaceholderText("切換已完成影片")
        self.pick.activated.connect(self.select)
        action(toolbar, "加入多個檔案", self.files)
        action(toolbar, "加入資料夾", self.folder)
        toolbar.addWidget(self.pick, 1)
        self.info = QLabel()
        toolbar.addWidget(self.info)
        self.run_button = action(toolbar, "開始批次辨識", self.begin)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("依清單順序處理，已辨識的檔案沿用原紀錄。雙擊已完成的列即可校對。")
        )
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["影片或音訊", "狀態", "說明", "資料夾"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(2, 160)
        self.table.setColumnWidth(3, 145)
        self.table.cellDoubleClicked.connect(lambda row, col: self.visit(row))
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        action(buttons, "開啟校對", lambda: self.visit(self.table.currentRow()))
        self.remove_button = action(buttons, "移出清單", self.remove)
        self.clear_button = action(buttons, "清空清單", self.clear)
        self.stop_button = action(buttons, "本檔完成後暫停", self.pause)
        self.message = QLabel(
            "加入資料夾只讀取該層，依檔名數字排序。移出清單會保留影音及校對紀錄。"
        )
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.refresh()
        if self.manifest.exists():
            try:
                self.add([Path(p) for p in load(self.manifest)], restoring=True)
            except Exception as exc:
                self.message.setText("無法還原清單 " + str(exc))

    def files(self):
        paths = QFileDialog.getOpenFileNames(self, "加入課程影音", "", FILTER)[0]
        if paths:
            self.add([Path(p) for p in paths])

    def folder(self):
        root = QFileDialog.getExistingDirectory(
            self, "加入資料夾內的影音，不含子資料夾"
        )
        if root:
            try:
                paths = sorted(
                    (
                        p
                        for p in Path(root).iterdir()
                        if p.is_file() and p.suffix.lower() in EXT
                    ),
                    key=natural,
                )
                self.add(paths)
            except OSError as exc:
                self.message.setText(str(exc))

    def inspect(self, entry):
        try:
            identity = key(entry.path)
            entry.identity = identity
            project = self.data / (identity + ".project.json")
            raw = self.data / (identity + ".raw.json")
            if project.exists() or raw.exists():
                entry.state, entry.note = "已有紀錄", "可直接校對"
            else:
                entry.state, entry.note = "待辨識", ""
        except OSError as exc:
            entry.state, entry.note = "失敗", str(exc)

    def add(self, paths, restoring=False):
        seen = {e.path for e in self.entries}
        count = 0
        for path in paths:
            path = path.resolve()
            if path in seen:
                continue
            seen.add(path)
            entry = Entry(path)
            self.inspect(entry)
            self.entries.append(entry)
            count += 1
        if not restoring:
            self.host.tabs.setCurrentWidget(self)
            self.message.setText(
                f"加入 {count} 個，略過重複 {len(paths) - count} 個。資料夾只讀取該層。"
            )
            self.store()
        self.refresh()

    def store(self):
        save(self.manifest, [str(e.path) for e in self.entries])

    def remove(self):
        row = self.table.currentRow()
        if row >= 0 and not self.running:
            self.entries.pop(row)
            self.store()
            self.refresh()

    def clear(self):
        if not self.running:
            self.entries.clear()
            self.store()
            self.refresh()

    def sync(self):
        self.pick.setCurrentIndex(self.pick.findData(str(self.host.path)))
        if self.host.path:
            self.pick.setToolTip(str(self.host.path))

    def refresh(self):
        self.table.setRowCount(len(self.entries))
        self.pick.clear()
        for i, entry in enumerate(self.entries):
            for j, value in enumerate(
                [entry.path.name, entry.state, entry.note, str(entry.path.parent)]
            ):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(i, j, cell)
            if entry.state in READY:
                self.pick.addItem(f"{i + 1} · {entry.path.name}", str(entry.path))
                self.pick.setItemData(
                    self.pick.count() - 1, str(entry.path), Qt.ToolTipRole
                )
        self.sync()
        failures = sum(e.state == "失敗" for e in self.entries)
        self.info.setText(
            f"可校對 {self.pick.count()} / {len(self.entries)}　失敗 {failures}"
        )
        self.stop_button.setEnabled(self.running and not self.paused)
        self.run_button.setEnabled(bool(self.entries) and not self.running)
        for btn in [self.remove_button, self.clear_button]:
            btn.setEnabled(not self.running)

    def select(self, index):
        path = self.pick.itemData(index)
        if path:
            self.visit(
                next(i for i, e in enumerate(self.entries) if str(e.path) == path)
            )

    def visit(self, row):
        if row < 0 or self.entries[row].state not in READY:
            self.message.setText("請選擇已完成或已有紀錄的影片。")
            return
        if self.host.job:
            self.sync()
            return
        entry = self.entries[row]
        path = entry.path
        try:
            changed = key(path) != entry.identity
        except OSError:
            changed = True
        if changed:
            self.inspect(entry)
            self.refresh()
            self.host.tabs.setCurrentWidget(self)
            self.message.setText("來源檔已移動或變更。請確認檔案後重新開始批次辨識。")
            return
        tab = self.host.tabs.currentIndex()
        if (
            path != self.host.path
            or not self.host.rows
            or self.host.raw.stem != entry.identity + ".raw"
        ):
            if not self.host.allow_switch():
                self.sync()
                return
            self.host.open(path)
        self.sync()
        if self.host.path == path and self.host.raw.stem == entry.identity + ".raw":
            self.host.tabs.setCurrentWidget(
                self.host.tabs.widget(0) if tab == 0 else self.host.transcript
            )

    def begin(self):
        if self.running or self.host.job:
            return
        for entry in self.entries:
            self.inspect(entry)
        self.prompt = ", ".join(self.host.db.get("課程提示詞", []))[:600]
        self.host.tabs.setCurrentWidget(self)
        self.running, self.paused = True, False
        self.lock(True)
        self.advance()

    def lock(self, busy):
        for w in [self.host.openBtn, self.host.start, self.host.retry]:
            w.setEnabled(not busy)
        self.host.proxyBtn.setEnabled(
            not busy
            and bool(self.host.path)
            and bool(self.host.original_info)
            and not self.host.proxy.exists()
        )

    def pause(self):
        self.paused = True
        self.stop_button.setEnabled(False)
        self.message.setText("本檔完成後暫停，按「開始批次辨識」繼續。")

    def advance(self):
        entry = next((e for e in self.entries if e.state == "待辨識"), None)
        if self.paused or entry is None:
            self.running = False
            self.lock(False)
            self.refresh()
            self.message.setText(
                ("已暫停。" if self.paused else "批次結束。")
                + "從上方選單切換影片，或雙擊清單校對。失敗項目可再次開始重試。"
            )
            return
        self.active = entry
        entry.state = "辨識中"
        self.seconds = None
        self.refresh()
        self.table.selectRow(self.entries.index(entry))
        self.message.setText("處理中  " + str(entry.path))
        proc = self.proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments(
            [
                "-X",
                "utf8",
                "-u",
                str(ROOT / "batch_worker.py"),
                str(entry.path),
                str(self.data),
                entry.identity,
                self.prompt,
            ]
        )
        proc.readyReadStandardOutput.connect(lambda: self.progress(proc))
        proc.finished.connect(lambda code, status: self.finish(proc, code))
        proc.errorOccurred.connect(
            lambda err: self.finish(proc, 1) if err == QProcess.FailedToStart else None
        )
        proc.start()

    def progress(self, proc):
        while proc.canReadLine():
            line = bytes(proc.readLine()).decode("utf8", "replace").strip()
            if line.startswith("duration "):
                self.seconds = float(line.split()[1])
                self.active.note = "載入模型中"
            elif self.seconds and re.fullmatch(r"\d+(\.\d+)?", line):
                self.active.note = f"{min(100, 100 * float(line) / self.seconds):.0f}%"
            self.table.item(self.entries.index(self.active), 2).setText(
                self.active.note
            )

    def finish(self, proc, code):
        if self.proc is not proc:
            return
        self.proc = None
        proc.deleteLater()
        entry = self.active
        if code:
            err = bytes(proc.readAllStandardError()).decode("utf8", "replace").strip()
            entry.state, entry.note = "失敗", err[-500:] or proc.errorString()
        else:
            entry.state, entry.note = "已完成", "可直接校對"
        self.refresh()
        QTimer.singleShot(0, self.advance)
