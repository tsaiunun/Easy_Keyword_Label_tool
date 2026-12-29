import re
import sys
import uuid
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import *

from audio_panel import AudioPanel
from batch_panel import BatchPanel
from marker_srt import MarkerDialog
from engine import BIN, ROOT, duration, flags, key, load, save, stamp
from review import export, search, srt
from video_view import INTERLACED, VideoView, preview_filter, video_info

DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DICT = DATA / "keywords.json"


def button(text, fn):
    x = QPushButton(text)
    x.clicked.connect(lambda: fn())
    return x


def box(*widgets):
    lay = QHBoxLayout()
    for w in widgets:
        lay.addWidget(w)
    return lay


def check(text, yes=True):
    x = QCheckBox(text)
    x.setChecked(yes)
    return x


def page(tabs, title):
    w = QWidget()
    tabs.addTab(w, title)
    return QVBoxLayout(w)


def table(titles):
    t = QTableWidget(0, len(titles))
    t.setHorizontalHeaderLabels(titles)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.horizontalHeader().setStretchLastSection(True)
    t.verticalHeader().setDefaultSectionSize(34)
    t.setWordWrap(False)
    return t


def fill(t, data):
    t.blockSignals(True)
    t.clearContents()
    t.setRowCount(len(data))
    for i, row in enumerate(data):
        for j, val in enumerate(row):
            cell = QTableWidgetItem(str(val))
            cell.setToolTip(str(val))
            t.setItem(i, j, cell)
    t.blockSignals(False)
    if data:
        t.selectRow(0)


def error(msg):
    QMessageBox.warning(None, "課程標記助手", str(msg))


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("課程標記助手   /   V4.1.3")
        self.resize(1330, 810)
        self.path = None
        self.rows = []
        self.marks = {}
        self.total = 0
        self.job = None
        self.end = None
        self.db = load(DICT if DICT.exists() else ROOT / "defaults.json")
        layout = QVBoxLayout(self)
        self.openBtn = button("開啟單檔", self.choose)
        self.source = QLabel("請選擇課程影片或音訊")
        self.start = button("辨識目前單檔", lambda: self.run(False))
        self.proxyBtn = button("建立快轉預覽", self.makeproxy)
        self.state = QLabel("本機處理")
        self.state.setWordWrap(True)
        layout.addLayout(box(self.openBtn, self.source, self.proxyBtn, self.start))
        layout.addWidget(self.state)
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        split = QSplitter()
        layout.addWidget(split, 1)
        pane = QWidget()
        left = QVBoxLayout(pane)
        split.addWidget(pane)
        self.player = QMediaPlayer()
        self.audio = QAudioOutput()
        self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget()
        self.view = VideoView(self.player, self.video)
        self.picture = QLabel("尚未載入影像")
        self.use_preview = check("使用流暢預覽", False)
        self.use_preview.setEnabled(False)
        self.use_preview.clicked.connect(self.switch_picture)
        left.addLayout(box(self.picture, self.use_preview))
        left.addWidget(self.video, 1)
        self.slider = QSlider(Qt.Horizontal)
        left.addWidget(self.slider)
        self.clock = QLabel("00:00:00")
        self.slider.sliderMoved.connect(self.seek)
        self.slider.sliderReleased.connect(lambda: self.seek(self.slider.value()))
        self.pending_seek = None
        self.player.mediaStatusChanged.connect(self.resume_picture)
        self.player.positionChanged.connect(self.position)
        self.player.errorOccurred.connect(
            lambda e, s: self.state.setText("預覽失敗  " + s)
        )
        show = check("畫面")
        show.toggled.connect(self.video.setVisible)
        left.addLayout(
            box(
                button("播放 / 暫停", self.toggle),
                self.clock,
                show,
                button("截圖", self.shot),
            )
        )
        self.sound = AudioPanel(self)
        left.addWidget(self.sound)
        self.detail = QTextBrowser()
        self.detail.setMaximumHeight(212)
        left.addWidget(self.detail)
        self.tabs = QTabWidget()
        split.addWidget(self.tabs)
        split.setSizes([530, 760])
        a = page(self.tabs, "候選片段")
        self.mode = QComboBox()
        self.mode.addItems(["全部", "cut", "egg"])
        self.merge = check("合併連續片段")
        self.near = check("含近音與拼寫")
        self.q = QLineEdit()
        self.q.setPlaceholderText("臨時搜尋，清空回到字庫")
        self.q.setClearButtonEnabled(True)
        a.addLayout(box(self.mode, self.near, self.merge, self.q))
        self.summary = QLabel()
        a.addWidget(self.summary)
        self.candidates = table(["開始", "結束", "判斷", "關鍵字"])
        a.addWidget(self.candidates)
        self.candidates.currentCellChanged.connect(self.describe)
        self.candidates.cellDoubleClicked.connect(lambda *_: self.preview("full"))
        a.addLayout(
            box(
                *[
                    button(s, lambda s=s: self.preview(s))
                    for s in ["聽開頭", "播放整段", "聽結尾", "關鍵字 ±3 秒"]
                ],
                button("定位字幕", self.locate),
            )
        )
        a.addLayout(
            box(
                button("保留", lambda: self.mark("保留")),
                button("標記", lambda: self.mark("標記")),
                button("匯出標記起訖 CSV", lambda: self.csv(True)),
                button("匯出目前清單", lambda: self.csv(False)),
                button("標記 SRT", lambda: MarkerDialog(self, DATA).exec()),
            )
        )
        for sig in [
            self.mode.currentIndexChanged,
            self.near.toggled,
            self.merge.toggled,
            self.q.textChanged,
        ]:
            sig.connect(self.refresh)
        c = page(self.tabs, "關鍵字與提示詞")
        c.addWidget(QLabel("每行一詞，亦可用頓號或逗號分隔。增減後按「套用並儲存」。"))
        self.fields = {}
        form = QFormLayout()
        c.addLayout(form)
        for label in ["顏色", "性別", "一般", "egg", "課程提示詞"]:
            field = QPlainTextEdit()
            field.setMaximumHeight(83)
            self.fields[label] = field
            form.addRow(("cut · " if label in self.db["cut"] else "") + label, field)
        self.putdb()
        c.addLayout(
            box(
                button("套用並儲存", self.applydb),
                button("匯入 JSON", self.importdb),
                button("另存 JSON", self.savedb),
            )
        )
        c.addWidget(
            QLabel("課程提示詞供下次辨識使用。近音、拼寫與錯字對照可在 JSON 編輯。")
        )
        b = page(self.tabs, "逐字稿校對")
        self.transcript = b.parentWidget()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("搜尋整份字幕")
        self.filter.setClearButtonEnabled(True)
        self.flag = check("僅列待檢查", False)
        self.stats = QLabel()
        b.addLayout(box(self.filter, self.flag, self.stats))
        self.lines = table(["開始", "檢查提示", "字幕"])
        self.lines.setColumnWidth(1, 180)
        b.addWidget(self.lines)
        self.lines.currentCellChanged.connect(self.line)
        self.lines.cellDoubleClicked.connect(lambda *_: self.hear())
        self.filter.textChanged.connect(self.listrows)
        self.flag.toggled.connect(self.listrows)
        self.edit = QPlainTextEdit()
        self.edit.setMaximumHeight(86)
        b.addWidget(self.edit)
        self.retry = button("重新辨識此句", lambda: self.run(True))
        b.addLayout(
            box(
                button("回聽 ±2 秒", self.hear),
                self.retry,
                button("儲存並確認", self.correct),
                button("還原原文", self.restore),
                button("匯出 SRT", self.subtitles),
            )
        )
        b.addWidget(
            QLabel("雙擊回聽。編輯後請先儲存再切換句子。修改句的命中時間採句首。")
        )
        self.batch = BatchPanel(self, DATA, toolbar)
        self.tabs.addTab(self.batch, "批次清單")
        if self.batch.entries:
            self.tabs.setCurrentWidget(self.batch)
        self.refresh()
        self.listrows()

    def allow_switch(self):
        i = self.current()
        if i is None or self.edit.toPlainText() == self.rows[i]["text"]:
            return True
        choice = QMessageBox.question(
            self,
            "尚未儲存的字幕",
            "切換前要儲存並確認目前字幕嗎？",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if choice == QMessageBox.Save:
            if not self.edit.toPlainText().strip():
                return False
            self.correct()
        return choice != QMessageBox.Cancel

    def putdb(self):
        for label, w in self.fields.items():
            w.setPlainText("、".join(self.db["cut"].get(label, self.db.get(label, []))))

    def applydb(self):
        for label, w in self.fields.items():
            target = self.db if label in ["egg", "課程提示詞"] else self.db["cut"]
            target[label] = list(
                dict.fromkeys(
                    t.strip()
                    for t in re.split("[、,，\\n]", w.toPlainText())
                    if t.strip()
                )
            )
        save(DICT, self.db)
        self.q.clear()
        self.refresh()
        self.listrows()
        self.state.setText("字庫已更新，搜尋結果已重算")

    def importdb(self):
        path = QFileDialog.getOpenFileName(self, "匯入字庫", "", "JSON (*.json)")[0]
        if not path:
            return
        try:
            x = load(Path(path))
            if not all(k in x["cut"] for k in ("顏色", "性別", "一般")):
                raise ValueError("缺少 cut 類別")
            for group in [
                *x["cut"].values(),
                x["egg"],
                x.get("課程提示詞", []),
                *x.get("近音候選", {}).values(),
                *x.get("拼寫候選", {}).values(),
            ]:
                if not isinstance(group, list) or not all(
                    isinstance(k, str) for k in group
                ):
                    raise ValueError("關鍵字格式不符")
            if not isinstance(x.get("待審錯字對照", {}), dict):
                raise ValueError("錯字對照格式不符")
        except Exception as e:
            return error(e)
        self.db = x
        self.putdb()
        self.applydb()

    def savedb(self):
        self.applydb()
        p = QFileDialog.getSaveFileName(
            self, "匯出字庫", "keywords.json", "JSON (*.json)"
        )[0]
        if p:
            save(Path(p), self.db)

    def choose(self):
        path = QFileDialog.getOpenFileName(
            self,
            "選擇課程",
            "",
            "影音 (*.m2ts *.mts *.ts *.mp4 *.mov *.avi *.mkv *.webm *.mp3 *.wav *.m4a *.flac);;全部 (*)",
        )[0]
        if path and self.allow_switch():
            self.open(Path(path))

    def open(self, path):
        try:
            total = duration(path)
            base = DATA / key(path)
            original = video_info(path)
            proxy = base.with_suffix(".smooth.preview.mp4")
            preview = video_info(proxy) if proxy.exists() else None
            raw = base.with_suffix(".raw.json")
            project = base.with_suffix(".project.json")
            state = load(project) if project.exists() else {}
            rows = (
                state.get("rows")
                if "rows" in state
                else load(raw)
                if raw.exists()
                else []
            )
        except Exception as e:
            return error(e)
        self.path = path
        self.total = total
        self.batch.sync()
        self.project = project
        self.raw = raw
        self.rows = rows
        self.marks = state.get("marks", {})
        self.end = None
        self.proxy = proxy
        self.original_info = original
        self.preview_info = preview
        self.use_preview.setEnabled(bool(preview))
        self.use_preview.setChecked(bool(preview))
        self.set_picture()
        self.proxyBtn.setEnabled(
            bool(original) and not self.batch.running and not preview
        )
        self.proxyBtn.setText("已建立預覽" if preview else "建立流暢預覽")
        self.source.setText(path.name + "   " + stamp(total))
        self.source.setToolTip(str(path))
        self.slider.setRange(0, int(total * 1000))
        self.filter.clear()
        self.flag.setChecked(False)
        self.q.clear()
        self.refresh()
        self.listrows()
        self.tabs.setCurrentIndex(0)
        self.state.setText(
            "已載入本機紀錄"
            if rows
            else "點選「辨識目前單檔」，完成後可在逐字稿校對頁檢查"
        )

    def set_picture(self, resume=None):
        preview = self.use_preview.isChecked()
        info = self.preview_info if preview else self.original_info
        self.pending_seek = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.pending_seek = resume
        self.view.configure(info[0] if info else "unknown")
        self.player.setSource(
            QUrl.fromLocalFile(str(self.proxy if preview else self.path))
        )
        if not info:
            self.picture.setText("純音訊")
            return
        field, rate, height = info
        mode = "預覽" if preview else "原檔"
        kind = (
            "即時去交錯"
            if field in INTERLACED
            else ("逐行" if field == "progressive" else "掃描方式未知")
        )
        scan = "i" if field in INTERLACED else "p" if field == "progressive" else ""
        self.picture.setText(f"{mode} · {height}{scan} · {rate:.2f} fps · {kind}")

    def switch_picture(self):
        ms = self.player.position()
        playing = self.player.isPlaying()
        self.set_picture((ms, playing))

    def resume_picture(self, status):
        if self.pending_seek is None or status != QMediaPlayer.MediaStatus.LoadedMedia:
            return
        ms, playing = self.pending_seek
        self.pending_seek = None
        self.player.setPosition(ms)
        if playing:
            self.player.play()

    def makeproxy(self):
        if self.job or self.batch.running or not self.path or not self.original_info:
            return
        if (
            QMessageBox.question(
                self,
                "建立流暢預覽",
                "以 FFmpeg 建立 720p 預覽，保留來源影格率，交錯影像會先以 BWDIF 去交錯。需要額外的時間和磁碟空間，是否繼續？",
            )
            != QMessageBox.Yes
        ):
            return
        self.player.pause()
        proc = self.job = QProcess(self)
        tmp = self.proxy.with_suffix(".part.mp4")
        proc.setProgram(str(BIN / "ffmpeg.exe"))
        proc.setArguments(
            [
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-i",
                str(self.path),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-vf",
                preview_filter(self.original_info),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-g",
                str(max(1, round(self.original_info[1]) or 30)),
                "-crf",
                "25",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                str(tmp),
            ]
        )

        def finish(code, *_):
            if not self.job:
                return
            self.job = None
            proc.deleteLater()
            self.openBtn.setEnabled(True)
            self.proxyBtn.setEnabled(True)
            if code or not tmp.exists():
                self.state.setText(
                    "預覽建立失敗，仍使用原檔。請確認有影像軌與足夠空間。"
                )
                return
            try:
                info = video_info(tmp)
                if not info:
                    raise ValueError("找不到預覽影像")
                tmp.replace(self.proxy)
            except Exception as exc:
                self.state.setText("預覽建立失敗  " + str(exc))
                return
            self.preview_info = info
            self.use_preview.setEnabled(True)
            self.use_preview.setChecked(True)
            self.proxyBtn.setEnabled(False)
            self.proxyBtn.setText("已建立預覽")
            self.switch_picture()
            self.state.setText("已載入流暢預覽，可取消勾選切回原檔。")

        proc.finished.connect(finish)
        proc.errorOccurred.connect(
            lambda e: finish(1) if e == QProcess.FailedToStart else None
        )
        self.openBtn.setEnabled(False)
        self.proxyBtn.setEnabled(False)
        self.state.setText("預覽建立中，完成後自動載入。")
        proc.start()

    def persist(self):
        if self.path:
            save(
                self.project,
                dict(source=str(self.path), rows=self.rows, marks=self.marks),
            )

    def position(self, ms):
        self.clock.setText(stamp(ms / 1000))
        if not self.slider.isSliderDown():
            self.slider.setValue(ms)
        if self.end is not None and ms >= self.end:
            self.end = None
            self.player.pause()

    def seek(self, ms):
        self.end = None
        self.player.setPosition(ms)

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def play(self, a, b):
        self.player.pause()
        self.seek(round(max(0, a) * 1000))
        self.end = round(min(b, self.total) * 1000)
        self.player.play()

    def shot(self):
        img = self.video.videoSink().videoFrame().toImage()
        if img.isNull():
            return error("請先播放影片")
        p = QFileDialog.getSaveFileName(
            self, "截圖", f"frame-{self.player.position()}.png", "PNG (*.png)"
        )[0]
        if p and not img.save(p):
            error("無法儲存截圖")

    def decision(self, g):
        states = {self.marks.get(h["id"], "待審") for h in g["items"]}
        return next(iter(states)) if len(states) == 1 else "部分已審"

    def refresh(self, *_):
        self.groups = search(
            self.rows,
            self.db,
            self.mode.currentText(),
            self.near.isChecked(),
            self.merge.isChecked(),
            self.total,
            self.q.text(),
        )
        items = [h for g in self.groups for h in g["items"]]
        n = sum(self.marks.get(h["id"]) == "標記" for h in items)
        self.summary.setText(
            f"{len(items)} 筆命中   /   {len(self.groups)} 段   /   標記 {n} 筆     前後各 30 秒，匯出依目前篩選"
        )
        fill(
            self.candidates,
            [
                [
                    stamp(g["a"]),
                    stamp(g["b"]),
                    self.decision(g),
                    "、".join(h["k"] for h in g["items"]),
                ]
                for g in self.groups
            ],
        )
        self.describe()

    def group(self):
        i = self.candidates.currentRow()
        if 0 <= i < len(self.groups):
            return self.groups[i]

    def describe(self, *_):
        g = self.group()
        self.detail.setPlainText(
            "\n\n".join(
                stamp(h["t"])
                + "  "
                + h["tag"]
                + "  "
                + h["k"]
                + "\n"
                + self.rows[h["i"]]["text"]
                for h in g["items"]
            )
            if g
            else "尚無符合的片段"
        )

    def preview(self, kind):
        g = self.group()
        if not g:
            return
        a, b = g["a"], g["b"]
        t = g["items"][0]["t"]
        if kind == "聽開頭":
            b = a + 3
        elif kind == "聽結尾":
            a = b - 3
        elif kind == "關鍵字 ±3 秒":
            a, b = t - 3, t + 3
        self.play(a, b)

    def mark(self, value):
        g = self.group()
        if not g:
            return
        i = self.candidates.currentRow()
        same = self.decision(g) == value
        for h in g["items"]:
            if same:
                self.marks.pop(h["id"], None)
            else:
                self.marks[h["id"]] = value
        self.persist()
        self.refresh()
        self.candidates.selectRow(i)

    def csv(self, only):
        if not self.groups:
            return error("目前沒有命中")
        if only and not any(
            self.marks.get(h["id"]) == "標記" for g in self.groups for h in g["items"]
        ):
            return error("請先標記片段")
        p = QFileDialog.getSaveFileName(
            self,
            "匯出",
            self.path.stem + ("-markers.csv" if only else "-review.csv"),
            "CSV (*.csv)",
        )[0]
        if p:
            export(
                p, self.path.name, self.groups, self.marks, self.merge.isChecked(), only
            )

    def listrows(self, *_):
        checks = [flags(r, self.db) for r in self.rows]
        self.visible = [
            i
            for i, r in enumerate(self.rows)
            if (not self.flag.isChecked() or checks[i])
            and self.filter.text().casefold() in r["text"].casefold()
        ]
        self.stats.setText(
            f"{len(self.rows)} 句  /  {sum(bool(x) for x in checks)} 待檢查"
        )
        fill(
            self.lines,
            [
                [
                    stamp(self.rows[i]["a"]),
                    checks[i] or ("已確認" if self.rows[i].get("checked") else ""),
                    self.rows[i]["text"],
                ]
                for i in self.visible
            ],
        )
        self.line()

    def current(self):
        i = self.lines.currentRow()
        return self.visible[i] if 0 <= i < len(self.visible) else None

    def line(self, *_):
        i = self.current()
        self.edit.setPlainText(self.rows[i]["text"] if i is not None else "")
        if i is not None:
            self.edit.setToolTip(self.rows[i].get("original", {}).get("text", ""))

    def locate(self):
        g = self.group()
        if g:
            self.filter.clear()
            self.flag.setChecked(False)
            self.tabs.setCurrentWidget(self.transcript)
            self.lines.selectRow(g["items"][0]["i"])

    def hear(self):
        i = self.current()
        if i is not None:
            self.play(self.rows[i]["a"] - 2, self.rows[i]["b"] + 2)

    def correct(self):
        i = self.current()
        text = self.edit.toPlainText().strip()
        if i is None or not text:
            return
        r = self.rows[i]
        if "original" not in r:
            r["original"] = r.copy()
        if text != r["text"]:
            r.pop("words", None)
            r["text"] = text
        r["checked"] = True
        self.updated()

    def restore(self):
        i = self.current()
        if i is not None and "original" in self.rows[i]:
            self.rows[i] = self.rows[i]["original"]
            self.updated()

    def updated(self):
        i = self.lines.currentRow()
        self.persist()
        self.refresh()
        self.listrows()
        if self.visible:
            self.lines.selectRow(min(i, len(self.visible) - 1))
        self.state.setText("校對已存檔，命中已重算。修改過的句子請重新確認標記。")

    def subtitles(self):
        if not self.rows:
            return
        p = QFileDialog.getSaveFileName(
            self, "匯出字幕", self.path.stem + ".srt", "SRT (*.srt)"
        )[0]
        if p:
            Path(p).write_text(srt(self.rows), encoding="utf-8-sig")

    def run(self, retry):
        if self.job or self.batch.running:
            return
        if not self.path:
            return error("請先選擇影音檔")
        self.target = self.current() if retry else None
        a, b = 0, self.total
        if retry:
            if self.target is None:
                return error("請先選取字幕")
            row = self.rows[self.target]
            a = max(0, row["a"] - 0.25)
            b = min(self.total, row["b"] + 0.25)
        elif self.rows:
            if (
                QMessageBox.question(
                    self,
                    "重新辨識",
                    "完成後將採用新字幕。原本的字幕與標記會備份，標記需重新確認。繼續嗎？",
                )
                != QMessageBox.Yes
            ):
                return
        self.temp = DATA / (uuid.uuid4().hex + ".json")
        self.player.pause()
        proc = self.job = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments(
            [
                "-X",
                "utf8",
                "-u",
                str(ROOT / "engine.py"),
                str(self.path),
                str(self.temp),
                str(a),
                str(b),
                "" if retry else ", ".join(self.db.get("課程提示詞", []))[:600],
                "retry" if retry else "full",
            ]
        )
        proc.readyReadStandardOutput.connect(lambda: self.progress(proc, b - a))
        proc.finished.connect(self.done)
        proc.errorOccurred.connect(
            lambda e: self.done(1) if e == QProcess.FailedToStart else None
        )
        for w in [self.openBtn, self.start, self.retry, self.edit]:
            w.setEnabled(False)
        self.tabs.setTabEnabled(self.tabs.indexOf(self.transcript), not retry)
        self.proxyBtn.setEnabled(False)
        self.state.setText("正在本機辨識，首次載入模型需要一些時間…")
        proc.start()

    def progress(self, proc, total):
        for val in bytes(proc.readAllStandardOutput()).decode().splitlines():
            try:
                self.state.setText(
                    f"辨識進度  {min(100, float(val) * 100 / total):.0f}%    {stamp(float(val))} / {stamp(total)}"
                )
            except ValueError:
                pass

    def done(self, code, *_):
        proc = self.job
        if proc is None:
            return
        self.job = None
        proc.deleteLater()
        for w in [self.openBtn, self.start, self.retry, self.edit]:
            w.setEnabled(True)
        self.tabs.setTabEnabled(self.tabs.indexOf(self.transcript), True)
        self.proxyBtn.setEnabled(bool(self.original_info) and not self.proxy.exists())
        if code or not self.temp.exists():
            self.state.setText("辨識未完成，保留原資料")
            return error(
                bytes(proc.readAllStandardError()).decode("utf8", "replace")[-750:]
                or proc.errorString()
            )
        result = load(self.temp)
        if not result:
            self.state.setText("未辨識到語音，保留原資料")
            return
        if self.target is not None:
            self.tabs.setCurrentWidget(self.transcript)
            self.filter.clear()
            self.flag.setChecked(False)
            self.lines.selectRow(self.target)
            self.edit.setPlainText("".join(r["text"] for r in result))
            self.state.setText(
                "新結果已放入編輯框，請比對表格原文。按「儲存並確認」才會採用。"
            )
            self.temp.unlink(missing_ok=True)
        else:
            if self.rows:
                save(
                    DATA / (self.raw.stem + "-" + uuid.uuid4().hex + ".backup.json"),
                    dict(rows=self.rows, marks=self.marks),
                )
            self.temp.replace(self.raw)
            self.rows = result
            self.marks = {}
            self.persist()
            for entry in self.batch.entries:
                if entry.path == self.path:
                    self.batch.inspect(entry)
            self.batch.refresh()
            self.filter.clear()
            self.flag.setChecked(False)
            self.refresh()
            self.listrows()
            self.tabs.setCurrentWidget(self.transcript)
            self.state.setText("辨識完成，已自動儲存。可勾選「僅列待檢查」回聽。")

    def closeEvent(self, event):
        if self.batch.running:
            self.tabs.setCurrentWidget(self.batch)
            self.batch.message.setText(
                "請先按「本檔完成後暫停」，待目前影片完成後即可關閉。"
            )
            event.ignore()
            return
        if self.job:
            self.state.setText("處理中，請待完成後再關閉。")
            event.ignore()
            return
        if not self.allow_switch():
            event.ignore()
            return
        self.player.stop()
        self.player.setSource(QUrl())
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(
        'QWidget{font-family:"Microsoft JhengHei UI";font-size:14px} QPushButton{padding:7px 9px;border:1px solid #73999c;border-radius:5px} QPushButton:hover,QTabBar::tab:selected{background:#116965;color:white} QTabBar::tab{padding:10px 18px} QLineEdit,QPlainTextEdit{padding:5px} QTableWidget{selection-background-color:#126e73;selection-color:white}'
    )
    w = Window()
    w.show()
    if len(sys.argv) > 1:
        w.open(Path(sys.argv[1]).resolve())
    sys.exit(app.exec())
