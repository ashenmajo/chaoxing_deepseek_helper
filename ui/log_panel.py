import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, 
    QTableWidget, QTableWidgetItem, QHeaderView, QTabWidget, QPushButton
)
from ui.md3_theme import MD3Card

class LogPanel(MD3Card):
    """
    Material 3 Expressive Telemetry & Answer Preview Panel.
    Contains rich log console and DeepSeek answer verification table.
    """

    def __init__(self, parent=None):
        super().__init__(
            title="📋 实时监控控制台与答题分析",
            subtitle="查看后台 Playwright CDP 交互日志及大模型答案回填数据",
            parent=parent
        )
        self.init_ui()

    def init_ui(self):
        # Tabs for Log and Answer Table
        self.tabs = QTabWidget()

        # Tab 1: Realtime Log Console
        log_widget = QWidget()
        log_layout = QVBoxLayout(log_widget)
        log_layout.setContentsMargins(6, 6, 6, 6)

        self.text_log = QTextEdit()
        self.text_log.setObjectName("ConsoleLog")
        self.text_log.setReadOnly(True)
        log_layout.addWidget(self.text_log)
        self.tabs.addTab(log_widget, "🖥️ 运行日志")

        # Tab 2: DeepSeek Answer Table
        table_widget = QWidget()
        tbl_layout = QVBoxLayout(table_widget)
        tbl_layout.setContentsMargins(6, 6, 6, 6)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["题号", "DeepSeek 推荐答案", "回填状态"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        tbl_layout.addWidget(self.table)
        self.tabs.addTab(table_widget, "🤖 DeepSeek 答题预览")

        self.add_widget(self.tabs)

        # Bottom buttons
        btn_bar = QHBoxLayout()
        self.btn_clear = QPushButton("🗑️ 清空日志")
        self.btn_clear.setObjectName("OutlinedButton")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.clear_logs)

        btn_bar.addStretch()
        btn_bar.addWidget(self.btn_clear)
        self.add_layout(btn_bar)

    def append_log(self, message: str, level: str = "info"):
        now = datetime.datetime.now().strftime("%H:%M:%S")
        color_map = {
            "info": "#A8C7FA",      # Google Material Blue
            "success": "#C4EED0",   # Material Mint Green
            "warning": "#FFE088",   # Material Amber
            "error": "#F2B8B5"      # Material Coral Red
        }
        color = color_map.get(level, "#E1E8F2")
        html_msg = f'<span style="color:#8E919A;">[{now}]</span> <span style="color:{color};">{message}</span><br>'
        self.text_log.insertHtml(html_msg)
        self.text_log.ensureCursorVisible()

    def update_quiz_answers(self, answers: dict):
        self.table.setRowCount(0)
        for q_num, ans in sorted(answers.items()):
            row = self.table.rowCount()
            self.table.insertRow(row)
            item_q = QTableWidgetItem(f"第 {q_num} 题")
            item_q.setTextAlignment(Qt.AlignCenter)
            item_a = QTableWidgetItem(str(ans))
            item_a.setTextAlignment(Qt.AlignCenter)
            item_s = QTableWidgetItem("✅ 自动回填成功")
            item_s.setTextAlignment(Qt.AlignCenter)
            
            self.table.setItem(row, 0, item_q)
            self.table.setItem(row, 1, item_a)
            self.table.setItem(row, 2, item_s)

    def clear_logs(self):
        self.text_log.clear()
        self.table.setRowCount(0)
