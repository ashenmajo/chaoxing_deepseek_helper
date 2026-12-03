from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QScrollArea, QSplitter, QLabel, QFrame
)

from config import AppConfig
from ui.md3_theme import MD3_STYLESHEET
from ui.status_card import StatusCard
from ui.control_card import ControlCard
from ui.settings_card import SettingsCard
from ui.log_panel import LogPanel
from core.task_worker import AutomationWorker

class MainWindow(QMainWindow):
    """
    Main application window redesigned with Material Design 3 Expressive (MD3E).
    """

    def __init__(self):
        super().__init__()
        self.config = AppConfig.load()
        self.worker: AutomationWorker = None

        self.init_window()
        self.init_ui()
        self.init_timer()

    def init_window(self):
        self.setWindowTitle("AutoCourse")
        self.resize(1160, 850)
        self.setStyleSheet(MD3_STYLESHEET)

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(18, 14, 18, 18)
        root_layout.setSpacing(14)

        # 1. Material 3 Top App Bar
        top_bar = QFrame()
        top_bar.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border: 1px solid #E0E2EC;
                border-radius: 20px;
            }
        """)
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(18, 12, 18, 12)
        top_layout.setSpacing(14)

        # App Brand Avatar & Title
        avatar = QLabel("🎓")
        avatar.setStyleSheet("""
            background-color: #D3E3FD;
            font-size: 20px;
            border-radius: 20px;
            padding: 8px 10px;
        """)
        top_layout.addWidget(avatar)

        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)
        lbl_app_title = QLabel("AutoCourse")
        lbl_app_title.setStyleSheet("font-size: 17px; font-weight: 800; color: #1A1C1E;")
        lbl_app_sub = QLabel("Chromium CDP 协议接管 • DeepSeek 网页端免 Key 答题 • 智能防暂停与自动切章")
        lbl_app_sub.setStyleSheet("font-size: 12px; color: #74777F;")
        title_layout.addWidget(lbl_app_title)
        title_layout.addWidget(lbl_app_sub)
        top_layout.addLayout(title_layout)

        top_layout.addStretch()

        # MD3 Design Chip Badge
        badge_md3 = QLabel("Material 3 Expressive")
        badge_md3.setStyleSheet("""
            background-color: #E8DEF8;
            color: #1D192B;
            font-size: 11px;
            font-weight: 700;
            padding: 6px 14px;
            border-radius: 12px;
        """)
        top_layout.addWidget(badge_md3)

        root_layout.addWidget(top_bar)

        # 2. Splitter for Dual-Pane layout
        splitter = QSplitter(Qt.Horizontal)

        # Left Scrollable Pane
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)

        left_widget = QWidget()
        left_vbox = QVBoxLayout(left_widget)
        left_vbox.setContentsMargins(0, 0, 8, 0)
        left_vbox.setSpacing(14)

        # Card 1: Status
        self.status_card = StatusCard(self.config, self)
        left_vbox.addWidget(self.status_card)

        # Card 2: Control
        self.control_card = ControlCard(self)
        self.control_card.start_clicked.connect(self.on_start)
        self.control_card.pause_clicked.connect(self.on_pause)
        self.control_card.stop_clicked.connect(self.on_stop)
        left_vbox.addWidget(self.control_card)

        # Card 3: Settings
        self.settings_card = SettingsCard(self.config, self)
        self.settings_card.config_changed.connect(self.on_config_changed)
        left_vbox.addWidget(self.settings_card)

        left_vbox.addStretch()
        left_scroll.setWidget(left_widget)

        # Right Log Pane
        self.log_panel = LogPanel(self)

        splitter.addWidget(left_scroll)
        splitter.addWidget(self.log_panel)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 5)

        root_layout.addWidget(splitter)

    def init_timer(self):
        """Auto refreshes the browser detection status every 3.5 seconds."""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.status_card.refresh_status)
        self.timer.start(3500)

    def on_config_changed(self, new_config: AppConfig):
        self.config = new_config
        self.status_card.config = new_config

    def on_start(self):
        if self.worker and self.worker.isRunning():
            self.worker.resume()
            self.control_card.set_running_state(True, paused=False)
            self.log_panel.append_log("▶ 任务已恢复运行", "info")
            return

        self.log_panel.append_log("🚀 正在启动自动化刷课与答题流程...", "info")
        self.control_card.set_running_state(True, paused=False)

        self.worker = AutomationWorker(self.config)
        self.worker.log_signal.connect(self.log_panel.append_log)
        self.worker.status_signal.connect(self.control_card.update_status)
        self.worker.chapter_signal.connect(self.control_card.update_chapter)
        self.worker.quiz_answer_signal.connect(self.log_panel.update_quiz_answers)
        self.worker.finished_signal.connect(self.on_worker_finished)
        self.worker.start()

    def on_pause(self):
        if self.worker and self.worker.isRunning():
            self.worker.pause()
            self.control_card.set_running_state(True, paused=True)
            self.log_panel.append_log("⏸ 任务已暂停", "warning")

    def on_stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)
            self.control_card.set_running_state(False)
            self.log_panel.append_log("⏹ 任务已手动停止", "warning")

    def on_worker_finished(self, success: bool, message: str):
        self.control_card.set_running_state(False)
        level = "success" if success else "error"
        self.log_panel.append_log(f"🏁 任务执行结果: {message}", level)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(1500)
        event.accept()
