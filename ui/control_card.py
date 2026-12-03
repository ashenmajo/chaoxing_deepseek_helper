from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QProgressBar
)
from ui.md3_theme import MD3Card

class ControlCard(MD3Card):
    """
    Material 3 Expressive Control Center Card.
    Provides hero state banner, current chapter status, progress indicator,
    and large pill control actions.
    """
    start_clicked = Signal()
    pause_clicked = Signal()
    stop_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(
            title="⚡ 自动化控制中枢",
            subtitle="实时调度视频挂机、题目提取、DeepSeek 答题与连续切章",
            parent=parent
        )
        self.init_ui()

    def init_ui(self):
        # 1. Hero Tonal Status Box
        self.hero_box = QFrame()
        self.hero_box.setStyleSheet("""
            QFrame {
                background-color: #F1F4FA;
                border: 1px solid #E0E2EC;
                border-radius: 16px;
            }
        """)
        hero_layout = QVBoxLayout(self.hero_box)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(10)

        # State indicator row
        state_row = QHBoxLayout()
        self.lbl_badge = QLabel("就绪")
        self.lbl_badge.setStyleSheet("""
            background-color: #D3E3FD;
            color: #041E49;
            font-size: 12px;
            font-weight: 700;
            padding: 4px 12px;
            border-radius: 10px;
        """)
        self.lbl_status = QLabel("系统状态: 等待启动")
        self.lbl_status.setStyleSheet("font-size: 14px; font-weight: 700; color: #1A1C1E;")
        state_row.addWidget(self.lbl_badge)
        state_row.addWidget(self.lbl_status)
        state_row.addStretch()
        hero_layout.addLayout(state_row)

        # Chapter info label
        self.lbl_chapter = QLabel("当前章节: 暂无任务运行")
        self.lbl_chapter.setStyleSheet("font-size: 13px; color: #44474E;")
        hero_layout.addWidget(self.lbl_chapter)

        # Progress bar
        self.prog_bar = QProgressBar()
        self.prog_bar.setFixedHeight(6)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setStyleSheet("""
            QProgressBar {
                background-color: #E0E2EC;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background-color: #0B57D0;
                border-radius: 3px;
            }
        """)
        self.prog_bar.setRange(0, 0)  # Indeterminate when running
        self.prog_bar.setVisible(False)
        hero_layout.addWidget(self.prog_bar)

        self.add_widget(self.hero_box)

        # 2. Hero Action Buttons Row
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_start = QPushButton("▶ 开始自动刷课与答题")
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.setFixedHeight(42)
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.clicked.connect(self.start_clicked)

        self.btn_pause = QPushButton("⏸ 暂停")
        self.btn_pause.setObjectName("TonalButton")
        self.btn_pause.setFixedHeight(42)
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.pause_clicked)

        self.btn_stop = QPushButton("⏹ 停止")
        self.btn_stop.setObjectName("OutlinedButton")
        self.btn_stop.setFixedHeight(42)
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_clicked)

        btn_layout.addWidget(self.btn_start, stretch=3)
        btn_layout.addWidget(self.btn_pause, stretch=1)
        btn_layout.addWidget(self.btn_stop, stretch=1)

        self.add_layout(btn_layout)

    def set_running_state(self, running: bool, paused: bool = False):
        self.btn_start.setEnabled(not running or paused)
        self.btn_pause.setEnabled(running and not paused)
        self.btn_stop.setEnabled(running)
        self.prog_bar.setVisible(running and not paused)

        if running:
            if paused:
                self.lbl_badge.setText("已暂停")
                self.lbl_badge.setStyleSheet("background-color: #FFE088; color: #2E1500; font-size: 12px; font-weight: 700; padding: 4px 12px; border-radius: 10px;")
                self.lbl_status.setText("系统状态: 自动化任务已暂停")
            else:
                self.lbl_badge.setText("运行中")
                self.lbl_badge.setStyleSheet("background-color: #C4EED0; color: #072711; font-size: 12px; font-weight: 700; padding: 4px 12px; border-radius: 10px;")
                self.lbl_status.setText("系统状态: 正在全自动刷视频与调用 DeepSeek 作答...")
        else:
            self.lbl_badge.setText("就绪")
            self.lbl_badge.setStyleSheet("background-color: #D3E3FD; color: #041E49; font-size: 12px; font-weight: 700; padding: 4px 12px; border-radius: 10px;")
            self.lbl_status.setText("系统状态: 等待启动")

    def update_chapter(self, chapter_title: str):
        self.lbl_chapter.setText(f"当前章节: {chapter_title}")

    def update_status(self, status_text: str):
        self.lbl_status.setText(f"系统状态: {status_text}")
