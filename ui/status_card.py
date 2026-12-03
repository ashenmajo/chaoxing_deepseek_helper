from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
)
from ui.md3_theme import MD3Card, MD3Chip
from core.browser_manager import BrowserManager
from config import AppConfig

class StatusCard(MD3Card):
    """
    Material 3 Expressive Card displaying browser CDP connection, 
    Chaoxing tab, DeepSeek tab, and direct action triggers.
    """
    status_refreshed = Signal(dict)

    def __init__(self, config: AppConfig, parent=None):
        super().__init__(
            title="🌐 浏览器与环境通信",
            subtitle="自动挂载 Chromium 调试端口 (CDP) 并发现活跃学习标签页",
            parent=parent
        )
        self.config = config
        self.init_ui()
        self.refresh_status()

    def init_ui(self):
        # 1. CDP Port Status Chip
        self.chip_cdp = MD3Chip("调试端口: 正在检测...", "neutral")
        self.add_widget(self.chip_cdp)

        # 2. Chaoxing tab row
        cx_row = QHBoxLayout()
        cx_row.setSpacing(8)
        self.chip_cx = MD3Chip("超星学习通页面: 正在检测...", "neutral")
        self.btn_open_cx = QPushButton("🌐 打开学习通")
        self.btn_open_cx.setObjectName("TonalButton")
        self.btn_open_cx.setCursor(Qt.PointingHandCursor)
        self.btn_open_cx.clicked.connect(self.on_open_chaoxing)
        cx_row.addWidget(self.chip_cx, stretch=1)
        cx_row.addWidget(self.btn_open_cx)
        self.add_layout(cx_row)

        # 3. DeepSeek tab row
        ds_row = QHBoxLayout()
        ds_row.setSpacing(8)
        self.chip_ds = MD3Chip("DeepSeek 网页端: 正在检测...", "neutral")
        self.btn_open_ds = QPushButton("🤖 打开 DeepSeek")
        self.btn_open_ds.setObjectName("TonalButton")
        self.btn_open_ds.setCursor(Qt.PointingHandCursor)
        self.btn_open_ds.clicked.connect(self.on_open_deepseek)
        ds_row.addWidget(self.chip_ds, stretch=1)
        ds_row.addWidget(self.btn_open_ds)
        self.add_layout(ds_row)

        # 4. Action buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.btn_launch_browser = QPushButton("🚀 启动调试浏览器")
        self.btn_launch_browser.setObjectName("PrimaryButton")
        self.btn_launch_browser.setCursor(Qt.PointingHandCursor)
        self.btn_launch_browser.clicked.connect(lambda: self.on_launch_browser(force_restart=False))

        self.btn_restart_browser = QPushButton("⚡ 强制重启")
        self.btn_restart_browser.setObjectName("TonalButton")
        self.btn_restart_browser.setCursor(Qt.PointingHandCursor)
        self.btn_restart_browser.setToolTip("强制清理后台残留进程并重新启动调试实例")
        self.btn_restart_browser.clicked.connect(lambda: self.on_launch_browser(force_restart=True))

        self.btn_refresh = QPushButton("🔄 刷新")
        self.btn_refresh.setObjectName("OutlinedButton")
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh_status)

        self.btn_shortcut = QPushButton("📌 创建快捷方式")
        self.btn_shortcut.setObjectName("OutlinedButton")
        self.btn_shortcut.setCursor(Qt.PointingHandCursor)
        self.btn_shortcut.clicked.connect(self.on_create_shortcut)

        btn_layout.addWidget(self.btn_launch_browser)
        btn_layout.addWidget(self.btn_restart_browser)
        btn_layout.addWidget(self.btn_refresh)
        btn_layout.addWidget(self.btn_shortcut)

        self.add_layout(btn_layout)

    def refresh_status(self):
        """Scans CDP endpoint and updates MD3 chips."""
        scan = BrowserManager.scan_tabs(self.config.cdp_port)
        if scan["alive"]:
            browser_name = scan["browser_info"] or "Chromium"
            tab_count = len(scan["tabs"])
            self.chip_cdp.set_status(
                "success",
                f"调试端口已就绪: 端口 {self.config.cdp_port} 正常在线 ({browser_name}，当前 {tab_count} 个页面)"
            )

            # Check Chaoxing
            if scan["chaoxing_tabs"]:
                cx = scan["chaoxing_tabs"][0]
                title = cx["title"] or "已检测到学习通页面"
                self.chip_cx.set_status("success", f"超星学习通: 已就绪 《{title}》")
            else:
                self.chip_cx.set_status("error", "超星学习通: 未检测到页面（请点击右侧【打开学习通】）")

            # Check DeepSeek
            if scan["deepseek_tabs"]:
                ds = scan["deepseek_tabs"][0]
                self.chip_ds.set_status("success", f"DeepSeek 网页端: 已检测到页面 ({ds['url']})")
            else:
                self.chip_ds.set_status("error", "DeepSeek 网页端: 未检测到页面（请点击右侧【打开 DeepSeek】）")
        else:
            self.chip_cdp.set_status(
                "error",
                f"调试端口未连接: 端口 {self.config.cdp_port} 离线 (请点击下方【启动调试浏览器】)"
            )
            self.chip_cx.set_status("neutral", "超星学习通: 浏览器尚未连接")
            self.chip_ds.set_status("neutral", "DeepSeek 网页端: 浏览器尚未连接")

        self.status_refreshed.emit(scan)

    def on_open_chaoxing(self):
        port = self.config.cdp_port
        if not BrowserManager.is_cdp_alive(port):
            self.on_launch_browser()
            return
        BrowserManager.open_tab("https://mooc1.chaoxing.com", port=port)
        QTimer.singleShot(1500, self.refresh_status)

    def on_open_deepseek(self):
        port = self.config.cdp_port
        if not BrowserManager.is_cdp_alive(port):
            self.on_launch_browser()
            return
        BrowserManager.open_tab("https://chat.deepseek.com", port=port)
        QTimer.singleShot(1500, self.refresh_status)

    def on_launch_browser(self, force_restart: bool = False):
        ok, msg = BrowserManager.launch_browser_debug(
            browser_type=self.config.browser_type,
            port=self.config.cdp_port,
            custom_path=self.config.custom_browser_path,
            force_restart=force_restart
        )
        QTimer.singleShot(2000, self.refresh_status)

    def on_create_shortcut(self):
        BrowserManager.create_desktop_shortcut(
            browser_type=self.config.browser_type,
            port=self.config.cdp_port
        )
