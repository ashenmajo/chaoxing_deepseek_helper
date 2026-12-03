import io
import os
import socket
import unittest
from unittest.mock import MagicMock, patch

import main


class _Response(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class MainStartupTests(unittest.TestCase):
    def test_helper_server_is_identified_by_health_marker(self):
        response = _Response(b'{"service":"chaoxing-deepseek-helper"}')
        with patch.object(main, 'urlopen', return_value=response):
            self.assertTrue(main.is_helper_server(8000))

    def test_other_service_is_not_reused(self):
        response = _Response(b'{"service":"another-application"}')
        with patch.object(main, 'urlopen', return_value=response):
            self.assertFalse(main.is_helper_server(8000))

    def test_occupied_default_port_uses_another_reserved_port(self):
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind((main.HOST, 0))
        blocker.listen(1)
        occupied_port = blocker.getsockname()[1]
        if occupied_port == 65535:
            blocker.close()
            self.skipTest('No adjacent port is available for this check')

        reserved = None
        try:
            with patch.object(main, 'DEFAULT_PORT', occupied_port), \
                    patch.object(main, 'PORT_SCAN_LIMIT', 2):
                selected_port, reserved = main.reserve_server_socket()
            self.assertEqual(selected_port, occupied_port + 1)
        finally:
            if reserved is not None:
                reserved.close()
            blocker.close()

    def test_windowed_server_disables_uvicorn_console_logging(self):
        config = object()
        server = MagicMock()
        with patch.object(main.uvicorn, 'Config', return_value=config) as make_config, \
                patch.object(main.uvicorn, 'Server', return_value=server):
            main.start_server('reserved-socket')
        make_config.assert_called_once_with(
            main.app,
            host=main.HOST,
            log_level='warning',
            log_config=None,
            access_log=False,
        )
        server.run.assert_called_once_with(sockets=['reserved-socket'])

    def test_waits_until_helper_server_is_ready(self):
        with patch.object(main, 'is_helper_server', side_effect=[False, False, True]), \
                patch.object(main.time, 'sleep'):
            self.assertTrue(main.wait_for_helper_server(8000, timeout=1))

    def test_frozen_windows_configures_qt_webengine(self):
        preserved_environment = os.environ.copy()
        try:
            with patch.object(main.sys, 'platform', 'win32'), \
                    patch.object(main.sys, 'frozen', True, create=True), \
                    patch.object(main.sys, '_MEIPASS', r'C:\bundle', create=True):
                for name in (
                    'QTWEBENGINEPROCESS_PATH',
                    'QTWEBENGINE_RESOURCES_PATH',
                    'QTWEBENGINE_LOCALES_PATH',
                    'QT_PLUGIN_PATH',
                    'QML2_IMPORT_PATH',
                    'QTWEBENGINE_DISABLE_SANDBOX',
                ):
                    os.environ.pop(name, None)

                main.configure_frozen_qt_webengine()

            qt_root = os.path.join(r'C:\bundle', 'PySide6')
            self.assertEqual(
                os.environ['QTWEBENGINEPROCESS_PATH'],
                os.path.join(qt_root, 'QtWebEngineProcess.exe'),
            )
            self.assertEqual(
                os.environ['QTWEBENGINE_RESOURCES_PATH'],
                os.path.join(qt_root, 'resources'),
            )
            self.assertEqual(os.environ['QTWEBENGINE_DISABLE_SANDBOX'], '1')
        finally:
            os.environ.clear()
            os.environ.update(preserved_environment)

    def test_source_run_keeps_qt_environment_unchanged(self):
        with patch.object(main.sys, 'platform', 'win32'), \
                patch.object(main.sys, 'frozen', False, create=True), \
                patch.dict(os.environ, {}, clear=True):
            main.configure_frozen_qt_webengine()
            self.assertNotIn('QTWEBENGINE_DISABLE_SANDBOX', os.environ)

if __name__ == '__main__':
    unittest.main()
