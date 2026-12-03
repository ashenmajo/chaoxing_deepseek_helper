import threading
import time

from playwright.sync_api import Browser, BrowserContext, sync_playwright

from config import AppConfig
from core.browser_manager import BrowserManager
from core.connection_recovery import BrowserDisconnected, is_connection_error
from core.event_bus import manager
from core.ulearning_controller import TARGET_URL, UlearningController


class UlearningWorker(threading.Thread):
    """Fill the current Ulearning quiz using its authenticated answer endpoint."""

    RECONNECT_TIMEOUT = 120.0

    def __init__(self, config: AppConfig):
        super().__init__(daemon=True)
        self.config = config
        self._is_running = True
        self._is_paused = False
        self.is_active = True
        self.reconnecting = False
        self._stop_event = threading.Event()
        self._browser = None
        self._page_url = None

    def stop(self):
        self._is_running = False
        self._is_paused = False
        self.is_active = False
        self._stop_event.set()

    def pause(self):
        self._is_paused = True

    def resume(self):
        self._is_paused = False

    def log(self, message, level="info"):
        manager.broadcast("log", {"message": message, "level": level})

    def _wait_if_paused(self):
        announced = False
        while self._is_running and self._is_paused:
            if not announced:
                manager.broadcast("status", {"status": "优学院刷题任务已暂停"})
                announced = True
            self._stop_event.wait(0.2)
        return self._is_running

    def run(self):
        recovery_started = None
        retry_delay = 1.0
        try:
            while self._is_running:
                try:
                    self._run_session()
                    break
                except Exception as exc:
                    if not is_connection_error(exc) or not self._is_running:
                        raise
                    if recovery_started is None:
                        recovery_started = time.monotonic()
                        self.log("浏览器连接中断，正在重新连接优学院页面。", "warning")
                    if time.monotonic() - recovery_started >= self.RECONNECT_TIMEOUT:
                        raise BrowserDisconnected("连接优学院页面超时") from exc
                    self.reconnecting = True
                    if self._stop_event.wait(retry_delay):
                        break
                    retry_delay = min(retry_delay * 2, 5.0)
        except Exception as exc:
            message = f"优学院刷题失败：{exc}"
            self.log(message, "error")
            manager.broadcast("finished", {"success": False, "message": message})
        finally:
            self.reconnecting = False
            self.is_active = False

    def _run_session(self):
        port = self.config.cdp_port
        manager.broadcast("status", {"status": "正在连接优学院测验页面..."})
        if not BrowserManager.is_cdp_alive(port):
            raise BrowserDisconnected(f"调试端口 {port} 暂不可用")

        with sync_playwright() as playwright:
            try:
                browser: Browser = playwright.chromium.connect_over_cdp(
                    BrowserManager.get_cdp_endpoint(port), timeout=10000
                )
            except Exception as exc:
                raise BrowserDisconnected(f"连接调试浏览器失败: {exc}") from exc
            self._browser = browser
            if not browser.contexts:
                raise RuntimeError("未检测到浏览器上下文")

            context: BrowserContext = browser.contexts[0]
            controller = UlearningController(context)
            page = controller.find_page(preferred_url=self._page_url)
            if not page:
                page = context.new_page()
                page.goto(TARGET_URL)
                self.log("已打开优学院，请登录并进入需要作答的测验页面。", "warning")
                manager.broadcast("finished", {
                    "success": False,
                    "message": "请在调试浏览器中登录优学院并进入具体测验页后重新开始",
                })
                return

            controller.page = page
            self._page_url = page.url
            title = page.title() or "优学院测验"
            manager.broadcast("chapter", {"title": title})
            self.log(f"已绑定优学院页面：{title}", "success")

            question_context = None
            for _ in range(40):
                if not self._wait_if_paused():
                    return
                question_context = controller.find_question_context()
                if question_context:
                    break
                page.wait_for_timeout(500)
            if not question_context:
                raise RuntimeError("当前优学院页面未检测到题目，请先进入具体测验")

            manager.broadcast("status", {"status": "正在读取当前测验题库..."})
            question_bank = controller.fetch_question_bank()
            if not question_bank:
                raise RuntimeError("当前测验题库为空")
            self.log(f"已读取当前测验题库，共 {len(question_bank)} 题。", "success")

            page_number = 0
            answered_total = 0
            incomplete_total = 0
            seen_pages = set()
            display_answers = {}
            display_questions = []

            while self._is_running:
                if not self._wait_if_paused():
                    return
                question_context = controller.find_question_context()
                if not question_context:
                    raise RuntimeError("翻页后未找到题目区域")
                frame, selector = question_context
                cards = controller._visible_cards(frame, selector)
                fingerprint = tuple(card.inner_text()[:200] for card in cards)
                if fingerprint in seen_pages:
                    self.log("检测到重复题页，已停止继续翻页。", "warning")
                    break
                seen_pages.add(fingerprint)
                page_number += 1
                manager.broadcast("status", {"status": f"正在填写第 {page_number} 页题目..."})

                results = controller.answer_current_page(frame, selector, question_bank)
                answered = sum(1 for item in results if item.get("answered"))
                incomplete = len(results) - answered
                answered_total += answered
                incomplete_total += incomplete
                self.log(
                    f"第 {page_number} 页共 {len(results)} 题，成功填写 {answered} 题。",
                    "success" if incomplete == 0 else "warning",
                )
                for item in results:
                    index = len(display_questions) + 1
                    display_questions.append({
                        "index": index,
                        "type": "优学院题目",
                        "title": item.get("title", ""),
                    })
                    if item.get("answered"):
                        display_answers[str(index)] = "、".join(item.get("answers", []))
                manager.broadcast("quiz_answers", {
                    "answers": display_answers,
                    "questions": display_questions,
                })
                manager.broadcast("progress", {
                    "type": "quiz",
                    "current": answered_total,
                    "total": len(question_bank),
                    "pct": min(100, round(answered_total * 100 / max(1, len(question_bank)))),
                })

                if page_number >= 100 or not controller.next_page(frame):
                    break
                page_changed = False
                for _ in range(30):
                    if not self._wait_if_paused():
                        return
                    page.wait_for_timeout(500)
                    next_context = controller.find_question_context()
                    if not next_context:
                        continue
                    next_frame, next_selector = next_context
                    next_fingerprint = tuple(
                        card.inner_text()[:200]
                        for card in controller._visible_cards(next_frame, next_selector)
                    )
                    if next_fingerprint and next_fingerprint != fingerprint:
                        page_changed = True
                        break
                if not page_changed:
                    self.log("点击下一页后题目未变化，已停止翻页并保留当前页面。", "warning")
                    break
                page.wait_for_timeout(max(0, int(self.config.answer_delay * 1000)))

            if not self._is_running:
                manager.broadcast("finished", {"success": False, "message": "任务已停止"})
                return

            if incomplete_total:
                message = f"已填写 {answered_total} 题，仍有 {incomplete_total} 题未匹配，已保留页面供核对"
                self.log(message, "warning")
                manager.broadcast("finished", {"success": False, "message": message})
                return

            submitted = False
            if self.config.auto_submit_test:
                current = controller.find_question_context()
                submitted = bool(current and controller.submit(current[0]))
                self.log("已点击提交试卷。" if submitted else "未找到提交按钮，答案已保留。", "success" if submitted else "warning")
            message = (
                f"优学院测验已填写并提交，共 {answered_total} 题"
                if submitted
                else f"优学院测验已填写，共 {answered_total} 题，请核对后提交"
            )
            manager.broadcast("finished", {"success": True, "message": message})
