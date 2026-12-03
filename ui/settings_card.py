from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QGridLayout,
    QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPushButton
)
from ui.md3_theme import MD3Card, MD3Switch
from config import AppConfig

class SettingsCard(MD3Card):
    """
    Material 3 Expressive Settings Card.
    Provides controls for browser selection, playback rate, muting, 
    DeepSeek mode, auto-submit preferences, and humanized delays.
    """
    config_changed = Signal(AppConfig)

    def __init__(self, config: AppConfig, parent=None):
        super().__init__(
            title="⚙️ 学习与答题参数设置",
            subtitle="调整视频播放倍速、免 Key 网页识别引擎与安全防封间隔",
            parent=parent
        )
        self.config = config
        self.init_ui()

    def init_ui(self):
        layout = QGridLayout()
        layout.setHorizontalSpacing(18)
        layout.setVerticalSpacing(12)

        # Row 0: Browser & Port
        lbl_b = QLabel("浏览器类型:")
        lbl_b.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.cb_browser = QComboBox()
        self.cb_browser.addItems(["Chrome 谷歌浏览器", "Edge 微软浏览器"])
        self.cb_browser.setCurrentIndex(0 if self.config.browser_type == "chrome" else 1)

        lbl_port = QLabel("调试端口:")
        lbl_port.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.sp_port = QSpinBox()
        self.sp_port.setRange(1024, 65535)
        self.sp_port.setValue(self.config.cdp_port)

        layout.addWidget(lbl_b, 0, 0)
        layout.addWidget(self.cb_browser, 0, 1)
        layout.addWidget(lbl_port, 0, 2)
        layout.addWidget(self.sp_port, 0, 3)

        # Row 1: Video Speed & Mute
        lbl_speed = QLabel("视频播放倍速:")
        lbl_speed.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.cb_speed = QComboBox()
        self.cb_speed.addItems(["1.0x (原速/最安全)", "1.25x (推荐均衡)", "1.5x (快速推进)"])
        speed_map = {1.0: 0, 1.25: 1, 1.5: 2}
        self.cb_speed.setCurrentIndex(speed_map.get(self.config.video_speed, 0))

        lbl_mute = QLabel("视频静音播放:")
        lbl_mute.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.sw_mute = MD3Switch(checked=self.config.video_mute)

        layout.addWidget(lbl_speed, 1, 0)
        layout.addWidget(self.cb_speed, 1, 1)
        layout.addWidget(lbl_mute, 1, 2)
        layout.addWidget(self.sw_mute, 1, 3, alignment=Qt.AlignLeft | Qt.AlignVCenter)

        # Row 2: DeepSeek Engine & Chapter Switch
        lbl_mode = QLabel("答题引擎:")
        lbl_mode.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.cb_mode = QComboBox()
        self.cb_mode.addItems(["已打开的 DeepSeek 网页端 (免Key/免费)", "🌐 DeepSeek 官方 API (备用)"])
        self.cb_mode.setCurrentIndex(0 if self.config.deepseek_mode == "web" else 1)
        self.cb_mode.currentIndexChanged.connect(self.on_mode_changed)

        lbl_switch = QLabel("全自动切下一章:")
        lbl_switch.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.sw_switch = MD3Switch(checked=self.config.auto_next_chapter)

        layout.addWidget(lbl_mode, 2, 0)
        layout.addWidget(self.cb_mode, 2, 1)
        layout.addWidget(lbl_switch, 2, 2)
        layout.addWidget(self.sw_switch, 2, 3, alignment=Qt.AlignLeft | Qt.AlignVCenter)

        # Row 3: Auto Submit & Answering Delay
        lbl_submit = QLabel("测验自动提交:")
        lbl_submit.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.sw_submit = MD3Switch(checked=self.config.auto_submit_test)

        lbl_delay = QLabel("单题间隔 (秒):")
        lbl_delay.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.sp_delay = QDoubleSpinBox()
        self.sp_delay.setRange(0.5, 10.0)
        self.sp_delay.setSingleStep(0.5)
        self.sp_delay.setValue(self.config.answer_delay)

        layout.addWidget(lbl_submit, 3, 0)
        layout.addWidget(self.sw_submit, 3, 1, alignment=Qt.AlignLeft | Qt.AlignVCenter)
        layout.addWidget(lbl_delay, 3, 2)
        layout.addWidget(self.sp_delay, 3, 3)

        # Row 4: API Key field
        self.lbl_api = QLabel("DeepSeek API Key:")
        self.lbl_api.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.txt_api = QLineEdit()
        self.txt_api.setPlaceholderText("选择 API 模式时在此输入 sk-xxxx")
        self.txt_api.setText(self.config.deepseek_api_key)
        self.lbl_api.setVisible(self.config.deepseek_mode == "api")
        self.txt_api.setVisible(self.config.deepseek_mode == "api")

        layout.addWidget(self.lbl_api, 4, 0)
        layout.addWidget(self.txt_api, 4, 1, 1, 3)

        # Row 5: Save button
        self.btn_save = QPushButton("💾 保存配置")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_settings)
        layout.addWidget(self.btn_save, 5, 0, 1, 4)

        self.add_layout(layout)

    def on_mode_changed(self, index: int):
        is_api = (index == 1)
        self.lbl_api.setVisible(is_api)
        self.txt_api.setVisible(is_api)

    def save_settings(self):
        self.config.browser_type = "chrome" if self.cb_browser.currentIndex() == 0 else "edge"
        self.config.cdp_port = int(self.sp_port.value())
        speed_vals = [1.0, 1.25, 1.5]
        self.config.video_speed = speed_vals[self.cb_speed.currentIndex()]
        self.config.video_mute = self.sw_mute.isChecked()
        self.config.deepseek_mode = "web" if self.cb_mode.currentIndex() == 0 else "api"
        self.config.auto_next_chapter = self.sw_switch.isChecked()
        self.config.auto_submit_test = self.sw_submit.isChecked()
        self.config.answer_delay = float(self.sp_delay.value())
        self.config.deepseek_api_key = self.txt_api.text().strip()

        self.config.save()
        self.config_changed.emit(self.config)
