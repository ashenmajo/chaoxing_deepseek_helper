from PySide6.QtCore import Qt, QRect, QPropertyAnimation, Property, Signal
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, 
    QAbstractButton
)
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush

# Material Design 3 Expressive (MD3E) Design Tokens
MD3_TOKENS = {
    # Brand & Primary
    "primary": "#0B57D0",             # Google Expressive Blue
    "primary_hover": "#0842A0",
    "on_primary": "#FFFFFF",
    "primary_container": "#D3E3FD",
    "on_primary_container": "#041E49",
    
    # Secondary & Tonal
    "secondary": "#4A6278",
    "secondary_container": "#D6E4F7",
    "on_secondary_container": "#061E31",
    
    # Surface & Backgrounds
    "surface": "#F8F9FC",
    "surface_container_lowest": "#FFFFFF",
    "surface_container_low": "#F1F4FA",
    "surface_container": "#E9EFF7",
    "surface_container_high": "#E1E8F2",
    "surface_variant": "#E0E2EC",
    "on_surface": "#1A1C1E",
    "on_surface_variant": "#44474E",
    
    # Outlines
    "outline": "#74777F",
    "outline_variant": "#C4C7C5",
    
    # Status Tones
    "success": "#146C2E",
    "success_container": "#C4EED0",
    "on_success": "#072711",
    
    "warning": "#8C5000",
    "warning_container": "#FFE088",
    "on_warning": "#2E1500",
    
    "error": "#BA1A1A",
    "error_container": "#FFDAD6",
    "on_error": "#410002"
}

MD3_STYLESHEET = """
/* ==========================================
   Material Design 3 Expressive Global Theme
   ========================================== */

* {
    font-family: 'Segoe UI Variable Display', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
    color: #1A1C1E;
}

QMainWindow, QDialog {
    background-color: #F8F9FC;
}

/* Scroll Area */
QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    border: none;
    background: transparent;
    width: 8px;
    margin: 4px 0px 4px 0px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #C4C7C5;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #74777F;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* Splitter */
QSplitter::handle {
    background-color: #E0E2EC;
    width: 1px;
}

/* Push Buttons (Filled Pill) */
QPushButton {
    font-size: 13px;
    font-weight: 600;
    border-radius: 18px;
    padding: 8px 18px;
    border: none;
}

QPushButton#PrimaryButton {
    background-color: #0B57D0;
    color: #FFFFFF;
}
QPushButton#PrimaryButton:hover {
    background-color: #0842A0;
}
QPushButton#PrimaryButton:pressed {
    background-color: #041E49;
}
QPushButton#PrimaryButton:disabled {
    background-color: #C4C7C5;
    color: #74777F;
}

/* Tonal Button */
QPushButton#TonalButton {
    background-color: #D3E3FD;
    color: #041E49;
}
QPushButton#TonalButton:hover {
    background-color: #C2D7FC;
}
QPushButton#TonalButton:pressed {
    background-color: #A8C7FA;
}
QPushButton#TonalButton:disabled {
    background-color: #E9EFF7;
    color: #8E919A;
}

/* Outlined Button */
QPushButton#OutlinedButton {
    background-color: transparent;
    color: #0B57D0;
    border: 1.5px solid #C4C7C5;
    border-radius: 18px;
}
QPushButton#OutlinedButton:hover {
    background-color: #EDF2F9;
    border-color: #0B57D0;
}
QPushButton#OutlinedButton:pressed {
    background-color: #D3E3FD;
}
QPushButton#OutlinedButton:disabled {
    border-color: #E0E2EC;
    color: #A0A2A8;
}

/* Input Fields (Outlined Field) */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #FFFFFF;
    border: 1.5px solid #C4C7C5;
    border-radius: 12px;
    padding: 8px 14px;
    font-size: 13px;
    selection-background-color: #D3E3FD;
    selection-color: #041E49;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 2px solid #0B57D0;
    background-color: #FFFFFF;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: none;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #E0E2EC;
    border-radius: 12px;
    padding: 4px;
    selection-background-color: #D3E3FD;
    selection-color: #041E49;
    outline: none;
}

/* Tab Widget (MD3 Segmented Bar) */
QTabWidget::pane {
    border: 1px solid #E0E2EC;
    border-radius: 16px;
    background-color: #FFFFFF;
    top: -1px;
}
QTabBar::tab {
    background-color: transparent;
    color: #44474E;
    font-size: 13px;
    font-weight: 600;
    padding: 10px 22px;
    border-radius: 18px;
    margin: 4px 6px;
}
QTabBar::tab:selected {
    background-color: #D3E3FD;
    color: #041E49;
}
QTabBar::tab:hover:!selected {
    background-color: #EDF2F9;
    color: #1A1C1E;
}

/* Table Widget */
QTableWidget {
    background-color: #FFFFFF;
    border: none;
    border-radius: 12px;
    gridline-color: #F1F4FA;
    font-size: 13px;
    selection-background-color: #D3E3FD;
    selection-color: #041E49;
}
QTableWidget QHeaderView::section {
    background-color: #F1F4FA;
    color: #44474E;
    font-weight: 600;
    padding: 8px 12px;
    border: none;
    border-bottom: 1.5px solid #E0E2EC;
}

/* Text Edit (Console Output) */
QTextEdit#ConsoleLog {
    background-color: #1A1C1E;
    color: #E1E8F2;
    border-radius: 14px;
    padding: 12px;
    font-family: 'Cascadia Code', 'Consolas', monospace;
    font-size: 12px;
    border: none;
}
"""

class MD3Card(QFrame):
    """
    Standard Material Design 3 Expressive Card Container.
    Features curved rounded corners, surface elevation tone, and header.
    """
    def __init__(self, title: str = "", subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("MD3Card")
        self.setStyleSheet("""
            QFrame#MD3Card {
                background-color: #FFFFFF;
                border: 1px solid #E0E2EC;
                border-radius: 20px;
            }
        """)

        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(18, 18, 18, 18)
        self.card_layout.setSpacing(14)

        if title:
            header_layout = QVBoxLayout()
            header_layout.setSpacing(2)
            self.lbl_title = QLabel(title)
            self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #1A1C1E;")
            header_layout.addWidget(self.lbl_title)

            if subtitle:
                self.lbl_sub = QLabel(subtitle)
                self.lbl_sub.setStyleSheet("font-size: 12px; color: #74777F;")
                header_layout.addWidget(self.lbl_sub)

            self.card_layout.addLayout(header_layout)

    def add_widget(self, widget: QWidget):
        self.card_layout.addWidget(widget)

    def add_layout(self, layout):
        self.card_layout.addLayout(layout)


class MD3Chip(QFrame):
    """
    Material 3 Tonal Status Chip (Used for Port,薛习通, and DeepSeek indicators).
    """
    def __init__(self, text: str = "", status: str = "neutral", parent=None):
        super().__init__(parent)
        self.setObjectName("MD3Chip")
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(12, 8, 12, 8)
        self.layout.setSpacing(8)

        self.dot = QLabel("●")
        self.dot.setStyleSheet("font-size: 14px;")
        self.lbl = QLabel(text)
        self.lbl.setStyleSheet("font-size: 13px; font-weight: 500;")

        self.layout.addWidget(self.dot)
        self.layout.addWidget(self.lbl)
        self.layout.addStretch()

        self.set_status(status, text)

    def set_status(self, status: str, text: str = ""):
        if text:
            self.lbl.setText(text)

        colors = {
            "success": {
                "bg": "#E6F4EA", "fg": "#137333", "border": "#CEEAD6", "dot": "#137333"
            },
            "warning": {
                "bg": "#FEF7E0", "fg": "#B06000", "border": "#FEEFC3", "dot": "#B06000"
            },
            "error": {
                "bg": "#FCE8E6", "fg": "#C5221F", "border": "#FAD2CF", "dot": "#C5221F"
            },
            "neutral": {
                "bg": "#F1F4FA", "fg": "#44474E", "border": "#E0E2EC", "dot": "#74777F"
            }
        }
        cfg = colors.get(status, colors["neutral"])
        self.setStyleSheet(f"""
            QFrame#MD3Chip {{
                background-color: {cfg['bg']};
                border: 1px solid {cfg['border']};
                border-radius: 14px;
            }}
        """)
        self.lbl.setStyleSheet(f"color: {cfg['fg']}; font-size: 13px; font-weight: 500;")
        self.dot.setStyleSheet(f"color: {cfg['dot']}; font-size: 14px;")


class MD3Switch(QAbstractButton):
    """
    Pure Material Design 3 Expressive Toggle Switch with smooth thumb animation.
    Track: 52px width, 32px height, 16px radius.
    Thumb: 24px diameter.
    """
    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(52, 32)
        self.setCursor(Qt.PointingHandCursor)

        self._thumb_pos = 28.0 if checked else 4.0
        self._anim = QPropertyAnimation(self, b"thumb_pos", self)
        self._anim.setDuration(160)

    @Property(float)
    def thumb_pos(self):
        return self._thumb_pos

    @thumb_pos.setter
    def thumb_pos(self, pos: float):
        self._thumb_pos = pos
        self.update()

    def nextCheckState(self):
        super().nextCheckState()
        start = self._thumb_pos
        end = 26.0 if self.isChecked() else 4.0
        self._anim.stop()
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Track colors
        if self.isChecked():
            track_color = QColor("#0B57D0")
            thumb_color = QColor("#FFFFFF")
            outline_color = QColor("#0B57D0")
        else:
            track_color = QColor("#E0E2EC")
            thumb_color = QColor("#74777F")
            outline_color = QColor("#74777F")

        # Draw track
        painter.setPen(QPen(outline_color, 1.5))
        painter.setBrush(QBrush(track_color))
        painter.drawRoundedRect(1, 1, 50, 30, 15, 15)

        # Draw thumb
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(thumb_color))
        painter.drawEllipse(QRect(int(self._thumb_pos), 4, 24, 24))
