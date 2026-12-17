import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtMultimedia import (
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QMediaDevices,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class AudioPanel(QWidget):
    """Route this player only. The level is pre-volume decoded PCM."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.player = window.player
        self.devices = QMediaDevices(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        bottom = QHBoxLayout()
        layout.addLayout(top)
        layout.addLayout(bottom)
        top.addWidget(QLabel("聲音輸出"))
        self.outputs = QComboBox()
        self.outputs.setMinimumContentsLength(10)
        self.outputs.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        top.addWidget(self.outputs, 1)
        self.reset = QPushButton("重新連線")
        top.addWidget(self.reset)
        self.mute = QCheckBox("靜音")
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(round(window.audio.volume() * 100))
        self.percent = QLabel()
        self.meter = QProgressBar()
        self.meter.setRange(0, 60)
        self.meter.setFormat("音軌電平")
        self.meter.setToolTip("解碼後、音量調整前的音軌訊號。即使靜音也會顯示。")
        self.meter.setStyleSheet(
            "QProgressBar{text-align:center;border:1px solid #73999c} QProgressBar::chunk{background:#49ba98}"
        )
        bottom.addWidget(self.mute)
        bottom.addWidget(self.volume, 2)
        bottom.addWidget(self.percent)
        bottom.addWidget(self.meter, 2)
        self.populate()
        self.devices.audioOutputsChanged.connect(self.changed)
        self.outputs.activated.connect(self.reconnect)
        self.reset.clicked.connect(self.reconnect)
        self.volume.valueChanged.connect(self.adjust)
        self.mute.toggled.connect(lambda value: self.window.audio.setMuted(value))
        self.adjust()
        fmt = QAudioFormat()
        fmt.setChannelCount(2)
        fmt.setSampleRate(48000)
        fmt.setSampleFormat(QAudioFormat.Int16)
        self.tap = QAudioBufferOutput(fmt, self)
        self.player.setAudioBufferOutput(self.tap)
        self.tap.audioBufferReceived.connect(self.measure)
        self.peak = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.display)
        self.timer.start(120)

    def populate(self):
        chosen = self.outputs.currentData()
        self.outputs.clear()
        default = self.devices.defaultAudioOutput()
        self.outputs.addItem(
            "系統預設 · " + (default.description() or "未偵測到裝置"), None
        )
        for dev in self.devices.audioOutputs():
            self.outputs.addItem(dev.description(), bytes(dev.id()))
        if chosen:
            self.outputs.setCurrentIndex(max(0, self.outputs.findData(chosen)))
        self.outputs.setToolTip(self.outputs.currentText())

    def changed(self):
        self.populate()
        self.reconnect()

    def reconnect(self, *_):
        chosen = self.outputs.currentData()
        dev = next(
            (x for x in self.devices.audioOutputs() if bytes(x.id()) == chosen),
            self.devices.defaultAudioOutput(),
        )
        self.outputs.setToolTip(self.outputs.currentText())
        if dev.isNull():
            self.window.state.setText("未找到音訊輸出。請連接耳機後按「重新連線」。")
            return
        old = self.window.audio
        new = QAudioOutput(dev, self)
        new.setVolume(old.volume())
        new.setMuted(old.isMuted())
        playing = self.player.isPlaying()
        self.player.pause()
        self.player.setAudioOutput(None)
        self.window.audio = new
        self.player.setAudioOutput(new)
        old.deleteLater()
        if self.player.hasAudio() and self.player.activeAudioTrack() < 0:
            self.player.setActiveAudioTrack(0)
        if playing:
            self.player.play()
        self.window.state.setText("已連線至 " + dev.description())

    def adjust(self):
        self.window.audio.setVolume(self.volume.value() / 100)
        self.percent.setText(str(self.volume.value()) + "%")

    def measure(self, buffer):
        if buffer.isValid():
            samples = buffer.constData().cast("h")
            self.peak = max(self.peak, max(map(abs, samples), default=0))

    def display(self):
        level = max(0, 60 + round(20 * math.log10(max(self.peak, 1) / 32768)))
        if self.player.isPlaying() and not self.player.hasAudio():
            self.meter.setFormat("無音軌")
        else:
            self.meter.setFormat("音軌電平")
        self.meter.setValue(level)
        self.peak = 0
