import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
import psutil


class BrowserManager:
    """
    Manages browser discovery, remote debugging port verification,
    browser launching, tab scanning, and direct page opening via Chromium DevTools Protocol (CDP).
    """

    @staticmethod
    def _open_local(url, timeout=2.0, method='GET'):
        """Never send loopback CDP traffic through a system/VPN proxy."""
        request = urllib.request.Request(url, method=method, headers={'User-Agent': 'Mozilla/5.0'})
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)

    @classmethod
    def is_cdp_alive(cls, port: int = 9222) -> bool:
        url = f"http://127.0.0.1:{port}/json/version"
        try:
            with cls._open_local(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        return False

    @classmethod
    def get_cdp_endpoint(cls, port: int = 9222) -> str:
        """Use the loopback WebSocket directly when Playwright attaches."""
        from urllib.parse import urlparse, urlunparse
        with cls._open_local(f'http://127.0.0.1:{port}/json/version') as response:
            endpoint = json.loads(response.read().decode('utf-8'))['webSocketDebuggerUrl']
        parsed = urlparse(endpoint)
        if parsed.scheme not in ('ws', 'wss') or not parsed.path.startswith('/devtools/browser/'):
            raise ValueError('浏览器返回的 CDP WebSocket 地址无效')
        return urlunparse(parsed._replace(netloc=f'127.0.0.1:{port}'))

    @staticmethod
    def get_browser_paths() -> dict[str, str]:
        """Detect the Microsoft Edge installation path on Windows."""
        paths = {}
        edge_candidates = [
            os.path.expandvars(
                r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
            ),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        ]
        for e in edge_candidates:
            if os.path.exists(e):
                paths["edge"] = e
                break

        return paths

    @staticmethod
    def is_browser_running(browser_name: str) -> bool:
        """Check whether Microsoft Edge is running."""
        exe_name = "msedge.exe"
        for p in psutil.process_iter(["name"]):
            try:
                if p.info["name"] and p.info["name"].lower() == exe_name:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return False

    @staticmethod
    def _browser_popen_kwargs() -> dict:
        """Build process options that also work from a windowed PyInstaller app."""
        environment = os.environ.copy()
        bundle_root = getattr(sys, "_MEIPASS", "")
        if bundle_root:
            normalized_bundle = os.path.normcase(os.path.normpath(bundle_root))

            def outside_bundle(entry):
                normalized = os.path.normcase(os.path.normpath(entry))
                return not (
                    normalized == normalized_bundle
                    or normalized.startswith(normalized_bundle + os.sep)
                )

            environment["PATH"] = os.pathsep.join(
                entry
                for entry in environment.get("PATH", "").split(os.pathsep)
                if outside_bundle(entry)
            )
        for name in (
            "QT_PLUGIN_PATH",
            "QML2_IMPORT_PATH",
            "QTWEBENGINEPROCESS_PATH",
            "QTWEBENGINE_RESOURCES_PATH",
            "QTWEBENGINE_LOCALES_PATH",
            "QTWEBENGINE_DISABLE_SANDBOX",
            "PYSIDE6_OPTION_PYTHON_ENUM",
            "QT_D3DCREATE_MULTITHREADED",
        ):
            environment.pop(name, None)
        for name in tuple(environment):
            if name.startswith("_PYI_"):
                environment.pop(name, None)

        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
            "env": environment,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
            )
        return kwargs

    @classmethod
    def _spawn_browser(cls, cmd):
        """Start Edge through Windows Shell when running from PyInstaller."""
        if os.name != "nt" or not getattr(sys, "frozen", False):
            return subprocess.Popen(cmd, **cls._browser_popen_kwargs())

        os.startfile(
            cmd[0],
            operation="open",
            arguments=subprocess.list2cmdline(cmd[1:]),
            cwd=os.path.dirname(cmd[0]),
        )
        return None

    @classmethod
    def _wait_for_cdp(cls, process, port: int, timeout: float = 12.0) -> tuple[bool, str]:
        """Wait until Chromium exposes CDP or reports an early process exit."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cls.is_cdp_alive(port):
                return True, ""
            if process is not None:
                exit_code = process.poll()
                if exit_code is not None:
                    return False, f"浏览器进程已退出（代码 {exit_code}）"
            time.sleep(0.2)
        return False, f"浏览器已启动，但调试端口 {port} 未响应"

    @staticmethod
    def kill_port_process(port: int = 9222):
        """Terminates any process currently holding the CDP port."""
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                cmdline = p.info.get("cmdline") or []
                if any(f"--remote-debugging-port={port}" in arg for arg in cmdline):
                    p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    @staticmethod
    def is_chaoxing_tab(url: str, title: str) -> bool:
        """Broad recognition of Xuexitong / Chaoxing course study tabs."""
        u = (url or "").lower()
        t = (title or "").lower()

        # Exclude unrelated portals, Daya plagiarism check, login/passport
        if any(
            bad in u for bad in ["dayainfo", "dayauser", "passport", "smas", "upload"]
        ):
            return False

        # Learning page paths
        if any(
            k in u
            for k in [
                "studentstudy",
                "mycourse",
                "clazzid",
                "courseid",
                "work/dohomework",
                "knowledge",
            ]
        ):
            return True
        # Title keywords
        if any(k in t for k in ["章节详情", "课程学习", "作业/考试"]):
            return True
        # Generic domains (only if not portal base)
        if "i.chaoxing.com" not in u and any(
            d in u
            for d in ["mooc1.chaoxing.com", "mooc2.chaoxing.com", "xuexitong.com"]
        ):
            return True
        return False

    @staticmethod
    def is_deepseek_tab(url: str, title: str) -> bool:
        """Broad recognition of DeepSeek tabs."""
        u = (url or "").lower()
        t = (title or "").lower()
        if "deepseek.com" in u or "chat.deepseek" in u:
            return True
        if "deepseek" in t or "深度求索" in t:
            return True
        return False

    @staticmethod
    def is_ulearning_tab(url: str, title: str) -> bool:
        """Recognize Ulearning login, course, homework, and exam pages."""
        u = (url or "").lower()
        t = (title or "").lower()
        return "ulearning.cn" in u or "优学院" in t

    @classmethod
    def open_tab(cls, url: str, port: int = 9222) -> bool:
        """Directly instructs the CDP browser to open a new tab with given URL."""
        if not cls.is_cdp_alive(port):
            return False
        try:
            import urllib.parse

            quoted_url = urllib.parse.quote(url, safe="")
            req_url = f"http://127.0.0.1:{port}/json/new?{quoted_url}"
            with cls._open_local(req_url, timeout=2.0, method='PUT') as resp:
                if resp.status in [200, 201]:
                    return True
        except Exception:
            try:
                # Fallback to GET
                with cls._open_local(
                    f"http://127.0.0.1:{port}/json/new?{quoted_url}", timeout=2.0
                ) as resp:
                    return True
            except Exception:
                pass
        return False

    @classmethod
    def scan_tabs(cls, port: int = 9222) -> dict:
        """
        Query CDP http://127.0.0.1:{port}/json to list open pages and identify
        Chaoxing and DeepSeek tabs.
        """
        res = {
            "alive": False,
            "browser_info": "",
            "tabs": [],
            "chaoxing_tabs": [],
            "deepseek_tabs": [],
            "ulearning_tabs": [],
        }
        if not cls.is_cdp_alive(port):
            return res

        try:
            # Get version info
            ver_url = f"http://127.0.0.1:{port}/json/version"
            with cls._open_local(ver_url, timeout=1.5) as resp:
                ver_data = json.loads(resp.read().decode("utf-8"))
                res["browser_info"] = ver_data.get("Browser", "")
                res["alive"] = True

            # Get tabs list
            list_url = f"http://127.0.0.1:{port}/json"
            with cls._open_local(list_url, timeout=1.5) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
                res["alive"] = True
                for t in targets:
                    target_type = t.get("type", "")
                    # Match visible pages
                    if target_type in ["page", "app"]:
                        url = t.get("url", "")
                        title = t.get("title", "")
                        tab_info = {
                            "id": t.get("id"),
                            "title": title,
                            "url": url,
                            "ws_url": t.get("webSocketDebuggerUrl"),
                        }
                        res["tabs"].append(tab_info)

                        if cls.is_chaoxing_tab(url, title):
                            res["chaoxing_tabs"].append(tab_info)

                        if cls.is_deepseek_tab(url, title):
                            res["deepseek_tabs"].append(tab_info)

                        if cls.is_ulearning_tab(url, title):
                            res["ulearning_tabs"].append(tab_info)
        except Exception as e:
            print(f"Error querying CDP tabs: {e}")

        return res

    @classmethod
    def launch_browser_debug(
        cls,
        browser_type: str = "edge",
        port: int = 9222,
        custom_path: str = "",
        force_restart: bool = False,
        app_mode: str = "chaoxing",
    ) -> tuple[bool, str]:
        """
        Launch Microsoft Edge with --remote-debugging-port, and automatically open
        both Xuexitong and DeepSeek if needed.
        """
        browser_type = "edge"
        paths = cls.get_browser_paths()
        exe_path = paths.get("edge")
        if not exe_path:
            return (
                False,
                "未找到 Microsoft Edge，请确认系统已安装 Edge。",
            )

        if force_restart:
            cls.kill_port_process(port)

        profile_dir = os.path.join(
            os.environ.get("LOCALAPPDATA", r"C:\Users\Public"),
            "ChaoxingDeepSeekProfile",
        )
        os.makedirs(profile_dir, exist_ok=True)

        platform_url = (
            "https://umooc.ulearning.cn/pc.html#/login"
            if app_mode == "ulearning"
            else "https://i.chaoxing.com"
        )
        platform_name = "优学院" if app_mode == "ulearning" else "学习通"

        # If already alive, just open the pages needed by the selected mode.
        if cls.is_cdp_alive(port):
            cls.open_tab(platform_url, port=port)
            if app_mode == "chaoxing":
                cls.open_tab("https://chat.deepseek.com", port=port)
            return (
                True,
                f"调试端口 {port} 已在线，已打开{platform_name}页面。",
            )

        cmd = [
            exe_path,
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile_dir}",
            platform_url,
        ]
        if app_mode == "chaoxing":
            cmd.append("https://chat.deepseek.com")
        try:
            process = cls._spawn_browser(cmd)
            ready, error = cls._wait_for_cdp(process, port)
            if not ready:
                return False, f"启动浏览器失败: {error}。请尝试“重启浏览器”。"
            return (
                True,
                f"已启动调试模式 {browser_type} (端口 {port})，并打开了{platform_name}。",
            )
        except Exception as e:
            return False, f"启动浏览器失败: {e}"

    @classmethod
    def create_desktop_shortcut(
        cls, browser_type: str = "edge", port: int = 9222
    ) -> tuple[bool, str]:
        """Create a desktop shortcut that launches Edge with remote debugging enabled."""
        browser_type = "edge"
        paths = cls.get_browser_paths()
        exe_path = paths.get("edge")
        if not exe_path:
            return False, "未找到 Microsoft Edge 安装路径"

        desktop = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
        if not os.path.exists(desktop):
            return False, "未找到桌面路径"

        profile_dir = os.path.join(
            os.environ.get("LOCALAPPDATA", r"C:\Users\Public"),
            "ChaoxingDeepSeekProfile",
        )
        os.makedirs(profile_dir, exist_ok=True)

        name = "Edge (学习通+DeepSeek专用)"
        shortcut_path = os.path.join(desktop, f"{name}.lnk")
        args = f'--remote-debugging-port={port} --remote-allow-origins=* --user-data-dir="{profile_dir}" https://i.chaoxing.com https://chat.deepseek.com'

        ps_script = f"""
        $WshShell = New-Object -comObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
        $Shortcut.TargetPath = "{exe_path}"
        $Shortcut.Arguments = '{args}'
        $Shortcut.Save()
        """
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                check=True,
                capture_output=True,
            )
            return True, f"已在桌面创建快捷方式: {name}"
        except Exception as e:
            return False, f"创建快捷方式失败: {e}"
