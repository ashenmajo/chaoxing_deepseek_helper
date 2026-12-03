import subprocess
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from core.browser_manager import BrowserManager


class BrowserLaunchTests(unittest.TestCase):
    def test_windowed_launch_detaches_and_discards_standard_handles(self):
        kwargs = BrowserManager._browser_popen_kwargs()

        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(kwargs["close_fds"])
        self.assertIn("env", kwargs)
        if hasattr(subprocess, "DETACHED_PROCESS"):
            self.assertTrue(kwargs["creationflags"] & subprocess.DETACHED_PROCESS)
            self.assertTrue(
                kwargs["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
            )

    def test_launch_reports_success_only_after_cdp_is_ready(self):
        process = MagicMock()
        process.poll.return_value = None
        with patch.object(
            BrowserManager, "get_browser_paths", return_value={"edge": r"C:\msedge.exe"}
        ), patch.object(
            BrowserManager, "is_cdp_alive", side_effect=[False, False, True]
        ), patch.object(
            BrowserManager, "_spawn_browser", return_value=process
        ) as spawn, patch("core.browser_manager.time.sleep"):
            success, message = BrowserManager.launch_browser_debug(
                browser_type="chrome", app_mode="ulearning"
            )

        self.assertTrue(success)
        self.assertIn("已启动调试模式 edge", message)
        spawn.assert_called_once()

    def test_launch_reports_early_browser_exit(self):
        process = MagicMock()
        process.poll.return_value = 7
        with patch.object(
            BrowserManager, "get_browser_paths", return_value={"edge": r"C:\msedge.exe"}
        ), patch.object(
            BrowserManager, "is_cdp_alive", return_value=False
        ), patch.object(
            BrowserManager, "_spawn_browser", return_value=process
        ):
            success, message = BrowserManager.launch_browser_debug(browser_type="edge")

        self.assertFalse(success)
        self.assertIn("浏览器进程已退出（代码 7）", message)

    def test_frozen_launch_environment_removes_bundle_and_qt_paths(self):
        bundle = r"C:\AutoCourse\_internal"
        path_value = os.pathsep.join(
            [
                bundle + r"\PySide6",
                bundle,
                bundle + r"\pywin32_system32",
                r"C:\Windows\System32",
            ]
        )
        with patch.object(sys, "_MEIPASS", bundle, create=True), patch.dict(
            os.environ,
            {
                "PATH": path_value,
                "QT_PLUGIN_PATH": bundle + r"\PySide6\plugins",
                "QTWEBENGINE_DISABLE_SANDBOX": "1",
                "_PYI_ARCHIVE_FILE": r"C:\AutoCourse\AutoCourse.exe",
            },
            clear=True,
        ):
            environment = BrowserManager._browser_popen_kwargs()["env"]

        self.assertEqual(environment["PATH"], r"C:\Windows\System32")
        self.assertNotIn("QT_PLUGIN_PATH", environment)
        self.assertNotIn("QTWEBENGINE_DISABLE_SANDBOX", environment)
        self.assertNotIn("_PYI_ARCHIVE_FILE", environment)

    def test_frozen_windows_launches_edge_through_shell(self):
        command = [r"C:\Edge\msedge.exe", "--remote-debugging-port=9222"]
        with patch.object(sys, "frozen", True, create=True), patch.object(
            os, "startfile", create=True
        ) as startfile:
            process = BrowserManager._spawn_browser(command)

        self.assertIsNone(process)
        startfile.assert_called_once_with(
            command[0],
            operation="open",
            arguments=subprocess.list2cmdline(command[1:]),
            cwd=r"C:\Edge",
        )


if __name__ == "__main__":
    unittest.main()
