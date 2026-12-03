import sys
import os
import json
import socket
import threading
import time
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen
import uvicorn

# Configure UTF-8 encoding for Windows standard output to avoid GBK print errors
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server import SERVICE_ID, app

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
PORT_SCAN_LIMIT = 50


def configure_frozen_qt_webengine():
    """Configure Qt WebEngine paths for the frozen Windows application."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return

    bundle_root = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    qt_root = os.path.join(bundle_root, "PySide6")
    qt_paths = {
        "QTWEBENGINEPROCESS_PATH": os.path.join(qt_root, "QtWebEngineProcess.exe"),
        "QTWEBENGINE_RESOURCES_PATH": os.path.join(qt_root, "resources"),
        "QTWEBENGINE_LOCALES_PATH": os.path.join(
            qt_root, "translations", "qtwebengine_locales"
        ),
        "QT_PLUGIN_PATH": os.path.join(qt_root, "plugins"),
        "QML2_IMPORT_PATH": os.path.join(qt_root, "qml"),
    }
    for name, value in qt_paths.items():
        os.environ.setdefault(name, value)

    # The Chromium sandbox cannot start its renderer from the windowed
    # PyInstaller bundle on some Windows systems, leaving a completely blank
    # native window. This application only renders its local loopback UI.
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")


def run_native_window(url):
    """Run AutoCourse in a native Qt window with an embedded web engine."""
    configure_frozen_qt_webengine()

    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QMainWindow

    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("AutoCourse")
    app.setOrganizationName("AutoCourse")

    window = QMainWindow()
    window.setWindowTitle("AutoCourse")
    window.resize(1280, 840)
    window.setMinimumSize(980, 680)

    view = QWebEngineView(window)
    retries = {"remaining": 20}

    def retry_failed_load(ok):
        if ok or retries["remaining"] <= 0:
            return
        retries["remaining"] -= 1
        QTimer.singleShot(500, lambda: view.setUrl(QUrl(url)))

    view.loadFinished.connect(retry_failed_load)
    view.setUrl(QUrl(url))
    window.setCentralWidget(view)
    window.show()
    window.raise_()
    window.activateWindow()
    return app.exec()


def is_helper_server(port, timeout=0.2):
    """Return whether port belongs to an already running helper instance."""
    try:
        with urlopen(f"http://{HOST}:{port}/api/health", timeout=timeout) as response:
            payload = json.load(response)
            return response.status == 200 and payload.get("service") == SERVICE_ID
    except (OSError, URLError, ValueError, json.JSONDecodeError):
        return False


def find_running_helper():
    for port in range(DEFAULT_PORT, DEFAULT_PORT + PORT_SCAN_LIMIT):
        if is_helper_server(port):
            return port
    return None


def reserve_server_socket():
    """Reserve a local port before the server thread starts to avoid bind races."""
    for port in range(DEFAULT_PORT, DEFAULT_PORT + PORT_SCAN_LIMIT):
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            server_socket.bind((HOST, port))
            server_socket.listen(2048)
            return port, server_socket
        except OSError:
            server_socket.close()
    raise RuntimeError(
        f"无法在 {DEFAULT_PORT}-{DEFAULT_PORT + PORT_SCAN_LIMIT - 1} 范围内找到可用端口"
    )


def start_server(server_socket):
    """Run FastAPI using the socket reserved by the main thread."""
    # PyInstaller's --windowed mode sets sys.stdout/sys.stderr to None. Uvicorn's
    # default formatter calls sys.stdout.isatty(), so disable its log config.
    config = uvicorn.Config(
        app,
        host=HOST,
        log_level="warning",
        log_config=None,
        access_log=False,
    )
    uvicorn.Server(config).run(sockets=[server_socket])


def wait_for_helper_server(port, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_helper_server(port, timeout=0.5):
            return True
        time.sleep(0.1)
    return False


def main():
    existing_port = find_running_helper()
    server_socket = None
    if existing_port is not None:
        port = existing_port
        reused_server = True
    else:
        port, server_socket = reserve_server_socket()
        reused_server = False

    url = f"http://{HOST}:{port}"
    print("=" * 65)
    print(" [AutoCourse] 正在启动控制台")
    print(f" 后端服务地址: {url}")
    print("=" * 65)

    # 1. Reuse an existing helper, or start one on the reserved port.
    if reused_server:
        print(f"[Server] 检测到已运行实例，复用端口 {port}。")
    else:
        if port != DEFAULT_PORT:
            print(f"[Server] 端口 {DEFAULT_PORT} 已被占用，自动改用端口 {port}。")
        server_thread = threading.Thread(
            target=start_server, args=(server_socket,), daemon=True
        )
        server_thread.start()

    if not wait_for_helper_server(port):
        raise RuntimeError(f"后端服务未能在端口 {port} 启动")

    # 2. Open the embedded native Windows window by default.
    if "--no-window" not in sys.argv and "--browser" not in sys.argv:
        try:
            print("[GUI] 正在打开 AutoCourse Windows 窗口...")
            run_native_window(url)
            return
        except Exception as exc:
            print(f"[GUI] Windows 窗口启动失败: {exc}")
            print("[Browser] 自动降级为系统默认浏览器...")
            webbrowser.open(url)
    elif "--browser" in sys.argv:
        print("[Browser] 正在为你打开系统默认浏览器...")
        webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n服务已停止。")


if __name__ == "__main__":
    main()
